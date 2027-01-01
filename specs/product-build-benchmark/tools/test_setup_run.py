import datetime, json, os, pathlib, pty, shutil, subprocess, sys, tempfile, unittest

HERE = pathlib.Path(__file__).resolve().parent
SCRIPT, FAKE = str(HERE / "setup_run.py"), str(HERE / "fake-claude")
PLAN = {"loggedIn": True, "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "max",
        "email": "someone@example.invalid", "orgName": "A Company"}


@unittest.skipUnless(shutil.which("jq") and shutil.which("git"), "the driver needs jq and git")
class Rehearsal(unittest.TestCase):
    def test_an_attempt_goes_through_end_to_end_without_a_model(self):
        work = pathlib.Path(tempfile.mkdtemp())
        r = subprocess.run([sys.executable, SCRIPT, "rehearse", "--work", str(work)], capture_output=True, text=True, timeout=280)
        self.assertEqual(r.returncode, 0, r.stdout + r.stderr)
        self.assertNotIn("FAIL", r.stdout)
        # read from the files and not from what the script says of itself: the driver's prompts are the ones that arrived
        robust = work / "cct-robust"
        written = {p.read_bytes() for p in (robust / "product/.cct/auto-build/rehearsal").glob("phase-*/*prompt*.md")}
        calls = [json.loads(l) for l in (robust / "fake/calls.jsonl").read_text().splitlines()]
        arrived = {(robust / "fake" / ("prompt-%03d.bin" % c["n"])).read_bytes() for c in calls if c["kind"] == "build"}
        self.assertEqual(len(written), 5)
        self.assertEqual(arrived, written)
        reviews = [(robust / "fake" / ("prompt-%03d.bin" % c["n"])).read_text() for c in calls if c["kind"] == "review"]
        self.assertTrue(any("app/three.txt" in text and "### Verdict" in text for text in reviews))
        self.assertEqual(json.loads((robust / "product/.cct/auto-build/rehearsal/state.json").read_text())["status"], "done")

    def test_a_folder_with_something_in_it_is_left_alone(self):
        work = pathlib.Path(tempfile.mkdtemp()); (work / "mine").write_text("x")
        r = subprocess.run([sys.executable, SCRIPT, "rehearse", "--work", str(work)], capture_output=True, text=True, timeout=60)
        self.assertEqual((r.returncode, [p.name for p in work.iterdir()]), (1, ["mine"]))


class Account(unittest.TestCase):
    def setUp(self):
        self.home = pathlib.Path(tempfile.mkdtemp())
        self.env = {"HOME": str(self.home), "PATH": os.environ["PATH"], "FAKE_DIR": str(self.home), "FAKE_LOGIN": json.dumps(PLAN)}
        self.statement = self.home / "credits-off.txt"

    def account(self, typed=None, **more):
        cmd = [sys.executable, SCRIPT, "account", "--claude", FAKE, "--statement", str(self.statement), "--operator", "Pat"]
        env = dict(self.env, **more)
        if typed is None:
            return subprocess.run(cmd, env=env, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=60)
        main, side = pty.openpty()
        os.write(main, typed.encode() + b"\n")
        try:
            return subprocess.run(cmd, env=env, stdin=side, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, timeout=60)
        finally:
            os.close(main); os.close(side)

    def stored(self, value):
        (self.home / ".claude.json").write_text(json.dumps({"oauthAccount": {"hasExtraUsageEnabled": value}}))

    def test_a_plan_login_and_a_persons_own_look_clear_the_day(self):
        r = self.account("off")
        self.assertEqual(r.returncode, 0, r.stdout)
        self.assertIn(datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d") + " Pat: ", self.statement.read_text())
        check = subprocess.run(["bash", str(HERE / "no-billing-check.sh")], env=dict(self.env, BENCH_CLAUDE=FAKE, BENCH_CREDITS_OFF=str(self.statement)),
                               cwd=self.home, capture_output=True, text=True)
        self.assertEqual(check.returncode, 0, check.stderr)   # the statement is the one the check wants

    def test_with_the_guard_first_on_the_path_the_real_claude_is_asked(self):
        guard, real = self.home / "g", self.home / "r"; guard.mkdir(); real.mkdir()
        (guard / "claude").symlink_to(HERE / "claude-guard"); (real / "claude").symlink_to(FAKE)
        cmd = [sys.executable, SCRIPT, "account"]
        both = dict(self.env, PATH="%s:%s:%s" % (guard, real, os.environ["PATH"]))
        r = subprocess.run(cmd, env=both, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
        self.assertIn("ok    the login is a plan's", r.stdout)
        r = subprocess.run([*cmd, "--claude", str(guard / "claude")], env=both, capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=30)
        self.assertEqual(r.returncode, 1)
        self.assertIn("only the guard", r.stdout)

    def test_nothing_personal_is_shown(self):
        out = self.account("off").stdout
        self.assertNotIn("example.invalid", out); self.assertNotIn("A Company", out)

    def test_without_a_person_who_looked_nothing_is_cleared_or_written(self):
        for typed in (None, "", "on", "yes"):
            self.assertEqual(self.account(typed).returncode, 1, typed)
            self.assertFalse(self.statement.exists())

    def test_a_stored_copy_that_says_on_outweighs_the_statement(self):
        self.stored(True)
        self.assertEqual(self.account("off").returncode, 1)
        self.assertFalse(self.statement.exists())
        self.stored(False)
        self.assertEqual(self.account("off").returncode, 0)

    def test_every_other_login_is_not_cleared(self):
        for login in ("[]", "nonsense", json.dumps(dict(PLAN, authMethod="console")), json.dumps(dict(PLAN, subscriptionType=None)),
                      json.dumps({"loggedIn": True, "authMethod": "oauth_token", "apiProvider": "firstParty"})):
            r = self.account("off", FAKE_LOGIN=login)
            self.assertEqual(r.returncode, 1, login)
            self.assertIn("FAIL  the login is a plan's", r.stdout, login)

    def test_a_key_on_the_machine_is_told_apart_from_the_login(self):
        r = self.account("off", DEEPSEEK_API_KEY="made-up")
        self.assertEqual(r.returncode, 1)
        self.assertIn("ok    the login is a plan's", r.stdout)
        self.assertIn("DEEPSEEK_API_KEY is set", r.stdout)
        self.assertNotIn("made-up", r.stdout)


class FakeClaude(unittest.TestCase):
    """The stand-in takes model and effort in the order the documentation of Claude Code gives."""
    def given(self, *flags, user=None, project=None, key=None, **env):
        home = pathlib.Path(tempfile.mkdtemp()); product = home / "product"
        for folder, data in ((home, user), (product, project)):
            (folder / ".claude").mkdir(parents=True)
            (folder / ".claude" / "settings.json").write_text(json.dumps(data or {}))
        subprocess.run([sys.executable, FAKE, "-p", *flags], cwd=product, input="build", text=True, capture_output=True, check=True,
                       env=dict({"HOME": str(home), "PATH": os.environ["PATH"], "FAKE_DIR": str(home)}, **env))
        call = json.loads((home / "calls.jsonl").read_text())
        return call[key] if key else (call["model"], call["effort"])

    def test_the_order_for_the_effort(self):
        old = {"model": "claude-sonnet-5", "effortLevel": "medium"}
        self.assertEqual(self.given(user=old), ("claude-sonnet-5", "medium"))
        self.assertEqual(self.given("--effort", "high", user=old)[1], "high")
        self.assertEqual(self.given("--effort", "high", user=old, CLAUDE_CODE_EFFORT_LEVEL="low")[1], "low")
        self.assertEqual(self.given("--effort", "high", user=dict(old, env={"CLAUDE_CODE_EFFORT_LEVEL": "low"}))[1], "low")
        self.assertEqual(self.given(user=dict(old, modelSettings={"claude-sonnet-5": {"effortLevel": "high"}}))[1], "high")
        self.assertEqual(self.given(user=dict(old, modelSettings={"claude-sonnet-5": {"effortLevel": "high"}}), project={"effortLevel": "low"})[1], "low")

    def test_newer_models_ignore_the_plain_key_in_the_users_file(self):
        for model in ("claude-sonnet-5-6", "claude-opus-5-5", "claude-haiku-5-5", "claude-fable-5-2"):
            new = {"model": model, "effortLevel": "medium"}
            self.assertEqual(self.given(user=new), (model, None))
            self.assertEqual(self.given(user=dict(new, modelSettings={model: {"effortLevel": "medium"}}))[1], "medium")
            self.assertEqual(self.given(user=new, project={"effortLevel": "low"})[1], "low")
        self.assertEqual(self.given(user={"model": "claude-fable-5-1", "effortLevel": "medium"})[1], "medium")

    def test_the_mode_of_the_settings_counts_if_no_flag_names_one(self):
        user = {"model": "a", "permissions": {"defaultMode": "acceptEdits"}}
        self.assertEqual(self.given(user=user, key="permission_mode"), "acceptEdits")
        self.assertEqual(self.given("--permission-mode", "plan", user=user, key="permission_mode"), "plan")
        self.assertEqual(self.given(user={"model": "a"}, key="permission_mode"), "default")

    def test_the_order_for_the_model(self):
        user = {"model": "a", "env": {"ANTHROPIC_MODEL": "b"}}
        self.assertEqual(self.given(user={"model": "a"})[0], "a")
        self.assertEqual(self.given(user=user)[0], "b")
        self.assertEqual(self.given("--model", "c", user=user)[0], "c")


if __name__ == "__main__":
    unittest.main()
