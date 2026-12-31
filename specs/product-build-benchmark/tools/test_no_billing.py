import datetime, json, os, pathlib, stat, subprocess, tempfile, unittest

HERE = pathlib.Path(__file__).resolve().parent
CHECK, GUARD = str(HERE / "no-billing-check.sh"), str(HERE / "claude-guard")


class NoBilling(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.fake = self.tmp / "claude-real"
        self.fake.write_text('#!/bin/sh\nif [ "$1" = auth ]; then echo \'{"loggedIn": true, "authMethod": "plan-login"}\'; else echo ran "$@"; fi\n')
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IEXEC)
        self.note = self.tmp / "credits-off.txt"
        self.note.write_text(datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d") + " operator: checked in the account's settings\n")
        clean = {k: v for k, v in os.environ.items() if not k.endswith(("_API_KEY", "_API_TOKEN")) and not k.startswith(("ANTHROPIC_", "CLAUDE_CODE_USE_"))}
        self.env = dict(clean, HOME=str(self.tmp), BENCH_CLAUDE=str(self.fake), BENCH_AUTH_METHOD="plan-login",
                        BENCH_CREDITS_OFF=str(self.note), BENCH_CALLS=str(self.tmp / "calls.jsonl"))
        self.env.pop("CLAUDE_CONFIG_DIR", None); self.env.pop("CCT_HOME", None)

    def check(self, *args, **more):
        return subprocess.run(["bash", CHECK, *args], env=dict(self.env, **more), capture_output=True, text=True, cwd=self.tmp)

    def test_a_clean_machine_passes(self):
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_every_billed_route_is_refused(self):
        for more in ({"ANTHROPIC_API_KEY": "x"}, {"ANTHROPIC_AUTH_TOKEN": "x"}, {"ANTHROPIC_BASE_URL": "https://gw"},
                     {"CLAUDE_CODE_USE_BEDROCK": "1"}, {"DEEPSEEK_API_KEY": "x"}, {"OPENAI_API_KEY": "x"},
                     {"BENCH_AUTH_METHOD": "api-key"}, {"BENCH_AUTH_METHOD": ""}, {"BENCH_CREDITS_OFF": ""}):
            self.assertEqual(self.check(**more).returncode, 1, more)

    def test_a_key_helper_a_keyed_reviewer_and_an_old_statement_are_refused(self):
        (self.tmp / ".claude").mkdir()
        (self.tmp / ".claude" / "settings.json").write_text('{"apiKeyHelper": "get-key"}')
        self.assertIn("apiKeyHelper", self.check().stderr)
        (self.tmp / ".claude" / "settings.json").write_text("{}")
        (self.tmp / ".cct").mkdir()
        (self.tmp / ".cct" / "providers.toml").write_text('[providers.x]\napi_key_env = "X_KEY"\n')
        self.assertIn("providers.toml", self.check().stderr)
        (self.tmp / ".cct" / "providers.toml").write_text('[providers.claude]\ntype = "cli"\n')
        self.assertEqual(self.check().returncode, 0)
        self.note.write_text("2020-01-01 operator\n")
        self.assertIn("not from today", self.check().stderr)

    def test_the_guard_refuses_a_call_with_a_key_and_records_the_others(self):
        r = subprocess.run(["bash", GUARD, "-p", "--model", "m", "hello"], env=dict(self.env, ANTHROPIC_API_KEY="x"), capture_output=True, text=True)
        self.assertEqual(r.returncode, 97)
        self.assertNotIn("ran", r.stdout)
        r = subprocess.run(["bash", GUARD, "-p", "--model", "m", "hello"], env=self.env, capture_output=True, text=True)
        self.assertEqual((r.returncode, r.stdout), (0, "ran -p --model m hello\n"))
        call = json.loads((self.tmp / "calls.jsonl").read_text())
        self.assertEqual(call["flags"], ["-p", "--model"])
        self.assertEqual(call["exit"], 0)
        self.assertLessEqual(call["start"], call["end"])


if __name__ == "__main__":
    unittest.main()
