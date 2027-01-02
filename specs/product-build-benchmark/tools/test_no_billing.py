import datetime, hashlib, json, os, pathlib, stat, subprocess, tempfile, time, unittest

HERE = pathlib.Path(__file__).resolve().parent
CHECK, GUARD = str(HERE / "no-billing-check.sh"), str(HERE / "claude-guard")


class NoBilling(unittest.TestCase):
    def setUp(self):
        self.tmp = pathlib.Path(tempfile.mkdtemp())
        self.fake = self.tmp / "claude-real"
        self.fake.write_text('#!/bin/sh\nif [ "$1" = auth ]; then cat "$FAKE_STATUS"; else echo ran "$@"; fi\n')
        self.fake.chmod(self.fake.stat().st_mode | stat.S_IEXEC)
        self.status = self.tmp / "status.json"
        self.login(authMethod="claude.ai", apiProvider="firstParty", subscriptionType="max")
        self.note = self.tmp / "credits-off.txt"
        self.note.write_text(datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%d") + " operator: checked in the account's settings\n")
        clean = {k: v for k, v in os.environ.items() if not k.endswith(("_API_KEY", "_API_TOKEN")) and not k.startswith(("ANTHROPIC_", "CLAUDE_CODE_"))}
        self.env = dict(clean, HOME=str(self.tmp), BENCH_CLAUDE=str(self.fake), FAKE_STATUS=str(self.status),
                        BENCH_CREDITS_OFF=str(self.note), BENCH_RECORD="none", BENCH_CALLS=str(self.tmp / "calls.jsonl"))
        self.env.pop("CLAUDE_CONFIG_DIR", None); self.env.pop("CCT_HOME", None)

    def login(self, **fields):
        self.status.write_text(json.dumps(dict({"loggedIn": True}, **fields)))

    def check(self, *args, **more):
        return subprocess.run(["bash", CHECK, *args], env=dict(self.env, **more), capture_output=True, text=True, cwd=self.tmp)

    def test_a_clean_machine_passes(self):
        r = self.check()
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_every_billed_route_is_refused(self):
        for more in ({"ANTHROPIC_API_KEY": "x"}, {"ANTHROPIC_AUTH_TOKEN": "x"}, {"ANTHROPIC_BASE_URL": "https://gw"},
                     {"CLAUDE_CODE_USE_BEDROCK": "1"}, {"DEEPSEEK_API_KEY": "x"}, {"OPENAI_API_KEY": "x"}, {"BENCH_CREDITS_OFF": ""}):
            self.assertEqual(self.check(**more).returncode, 1, more)

    OTHER_ROUTES = ("CLAUDE_CODE_USE_MANTLE", "CLAUDE_CODE_USE_ANTHROPIC_AWS", "CLAUDE_CODE_USE_GATEWAY", "CLAUDE_CODE_USE_SOMETHING_NEW",
                    "ANTHROPIC_BASE_URL", "ANTHROPIC_FOUNDRY_BASE_URL", "ANTHROPIC_BEDROCK_MANTLE_BASE_URL", "ANTHROPIC_AWS_BASE_URL",
                    "ANTHROPIC_FOUNDRY_RESOURCE", "ANTHROPIC_FOUNDRY_AUTH_TOKEN", "ANTHROPIC_UNIX_SOCKET", "ANTHROPIC_IDENTITY_TOKEN",
                    "ANTHROPIC_CUSTOM_HEADERS", "ANTHROPIC_SOMETHING_NEW", "CLAUDE_CODE_OAUTH_TOKEN", "CLAUDE_CODE_API_KEY_FILE_DESCRIPTOR",
                    "AWS_BEARER_TOKEN_BEDROCK", "CLAUDE_CODE_SIMPLE",
                    "CLAUDE_CODE_HOST_AUTH_ENV_VAR", "CLAUDE_CODE_HOST_CREDS_FILE", "CLAUDE_CODE_HOST_SOMETHING_NEW",
                    "CLAUDE_GATEWAY_KEY_EXCHANGES", "CLAUDE_GATEWAY_SOMETHING_NEW", "CLAUDE_CODE_PROVIDER_MANAGED_BY_HOST",
                    "CLAUDE_CODE_SESSION_ACCESS_TOKEN")
    NO_ROUTE = ("ANTHROPIC_MODEL", "ANTHROPIC_SMALL_FAST_MODEL", "ANTHROPIC_DEFAULT_OPUS_MODEL", "ANTHROPIC_LOG",
                "CLAUDE_CODE_USE_POWERSHELL_TOOL", "CLAUDE_CODE_EFFORT_LEVEL", "HOOK_STOP_BLOCK")

    def test_every_other_route_is_refused_before_one_launch_also_one_nobody_listed(self):
        for name in self.OTHER_ROUTES:
            r = self.check("--launch", "-p", **{name: "1"})
            self.assertEqual(r.returncode, 1, name)
            self.assertIn(name + " is set", r.stderr)
        for name in self.NO_ROUTE:
            r = self.check("--launch", "-p", **{name: "1"})
            self.assertEqual((r.returncode, r.stderr), (0, ""), name)
        self.assertEqual(self.check("--launch", "-p", ANTHROPIC_BASE_URL="").returncode, 0)

    def test_every_other_route_is_refused_in_a_settings_file_too(self):
        (self.tmp / ".claude").mkdir()
        path = self.tmp / ".claude" / "settings.local.json"
        for name in self.OTHER_ROUTES:
            path.write_text(json.dumps({"env": {"HOOK_STOP_BLOCK": "false", name: "1"}}))
            r = self.check("--launch", "-p")
            self.assertEqual(r.returncode, 1, name)
            self.assertIn("sets " + name, r.stderr)
        path.write_text(json.dumps({"env": dict({name: "1" for name in self.NO_ROUTE}, ANTHROPIC_BASE_URL="")}))
        r = self.check("--launch", "-p")
        self.assertEqual((r.returncode, r.stderr), (0, ""))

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

    def test_only_a_plan_login_passes(self):
        for fields in ({"authMethod": "console", "apiProvider": "firstParty", "subscriptionType": "max"},
                       {"authMethod": "claude.ai", "apiProvider": "bedrock", "subscriptionType": "max"},
                       {"authMethod": "claude.ai", "apiProvider": "firstParty"},
                       {"authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "free"},
                       {"authMethod": "oauth_token", "apiProvider": "firstParty"},
                       {"authMethod": "api_key", "apiProvider": "firstParty", "subscriptionType": "max"}):
            self.login(**fields)
            self.assertEqual(self.check().returncode, 1, fields)
        self.status.write_text(json.dumps({"loggedIn": False, "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "max"}))
        self.assertEqual(self.check().returncode, 1)
        self.status.write_text("not json")
        self.assertEqual(self.check().returncode, 1)

    def test_an_answer_the_check_does_not_recognise_is_refused(self):
        good = self.status.read_text()
        for text in ("[]", "[%s]" % good, "{}", "null", "true", "1", '"plan"', "plan", "", good + good, good[:-1],
                     '{"loggedIn": "true", "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": "max"}',
                     '{"loggedIn": true, "authMethod": "claude.ai", "apiProvider": "firstParty", "subscriptionType": ["max"]}'):
            self.status.write_text(text)
            r = self.check()
            self.assertEqual(r.returncode, 1, text)
            self.assertIn("Claude Code: ", r.stderr, text)
        self.status.write_text(good)
        self.assertEqual(self.check().returncode, 0)

    def test_a_parser_that_fails_or_says_nothing_clears_nothing(self):
        (self.tmp / ".claude").mkdir(); (self.tmp / ".claude" / "settings.json").write_text("{}")
        self.assertEqual(self.check().returncode, 0)
        broken = self.tmp / "bin"; broken.mkdir()
        for body in ("exit 1", "exit 0", "echo Traceback >&2; exit 1"):
            (broken / "python3").write_text("#!/bin/sh\n%s\n" % body); (broken / "python3").chmod(0o755)
            r = self.check(PATH="%s:%s" % (broken, self.env["PATH"]))
            self.assertEqual(r.returncode, 1, body)
            self.assertIn("Claude Code: ", r.stderr)
            self.assertIn("settings.json is not cleared", r.stderr)

    def test_a_settings_file_that_cannot_be_judged_is_refused(self):
        (self.tmp / ".claude").mkdir()
        for text in ("[]", "null", "", "{", '{"env": ["ANTHROPIC_API_KEY=x"]}'):
            (self.tmp / ".claude" / "settings.json").write_text(text)
            self.assertEqual(self.check("--launch", "-p").returncode, 1, text)

    def test_what_one_launch_reads_is_checked(self):
        project = self.tmp / "product"; (project / ".claude").mkdir(parents=True)
        launch = lambda *a: subprocess.run(["bash", CHECK, "--launch", *a], env=self.env, capture_output=True, text=True, cwd=project)
        self.assertEqual(launch("-p", "hello").returncode, 0)
        (project / ".claude" / "settings.local.json").write_text('{"env": {"ANTHROPIC_API_KEY": "k"}}')
        self.assertIn("sets ANTHROPIC_API_KEY", launch("-p").stderr)
        (project / ".claude" / "settings.local.json").write_text('{"env": {"ANTHROPIC_BASE_URL": "https://gw"}}')
        self.assertEqual(launch("-p").returncode, 1)
        (project / ".claude" / "settings.local.json").unlink()
        other = self.tmp / "other.json"; other.write_text('{"apiKeyHelper": "x"}')
        self.assertEqual(launch("--settings", str(other)).returncode, 1)
        self.assertEqual(launch("--settings=" + str(other)).returncode, 1)
        self.assertEqual(launch("--settings", '{"env": {"OPENAI_API_KEY": "k"}}').returncode, 1)
        self.assertEqual(launch("--bare", "-p").returncode, 1)
        self.assertEqual(launch("--settings", '{"model": "claude-sonnet-5"}').returncode, 0)

    def test_a_launch_in_a_subdirectory_reads_the_files_of_the_repository(self):
        project = self.tmp / "product"; deep = project / "app" / "src"; deep.mkdir(parents=True)
        subprocess.run(["git", "init", "-q", str(project)], check=True)
        (project / ".claude").mkdir(); own = project / ".claude" / "settings.local.json"
        launch = lambda at: subprocess.run(["bash", CHECK, "--launch", "-p"], env=self.env, capture_output=True, text=True, cwd=at)
        own.write_text('{"apiKeyHelper": "get-key"}')
        for at in (project, project / "app", deep):
            self.assertIn("apiKeyHelper", launch(at).stderr, at)
        own.write_text('{"env": {"ANTHROPIC_BASE_URL": "https://gw"}}')
        self.assertEqual(launch(deep).returncode, 1)
        own.write_text("{}")
        self.assertEqual((launch(deep).returncode, launch(deep).stderr), (0, ""))

    def test_a_launch_in_a_worktree_reads_the_local_file_of_the_main_checkout(self):
        project, tree = self.tmp / "product", self.tmp / "tree"
        git = lambda *a: subprocess.run(["git", "-C", str(project), "-c", "user.name=x", "-c", "user.email=x@example.invalid", *a], check=True, capture_output=True)
        project.mkdir(); git("init", "-q"); git("commit", "-q", "--allow-empty", "-m", "start"); git("worktree", "add", "-q", str(tree))
        (project / ".claude").mkdir(); (project / ".claude" / "settings.local.json").write_text('{"apiKeyHelper": "get-key"}')
        r = subprocess.run(["bash", CHECK, "--launch", "-p"], env=self.env, capture_output=True, text=True, cwd=tree)
        self.assertIn("apiKeyHelper", r.stderr)

    def test_a_settings_file_that_moves_the_configuration_is_refused(self):
        (self.tmp / ".claude").mkdir()
        for name in ("CLAUDE_CONFIG_DIR", "CCT_HOME", "CCT_PROVIDER_PROFILE"):
            (self.tmp / ".claude" / "settings.json").write_text(json.dumps({"env": {name: "/elsewhere"}}))
            r = self.check("--launch", "-p")
            self.assertEqual(r.returncode, 1, name)
            self.assertIn("sets " + name, r.stderr)

    def test_the_reviewer_file_cct_was_told_to_use_is_checked(self):
        other = self.tmp / "other.toml"; other.write_text('[providers.x]\napi_key_env = "X_KEY"\n')
        self.assertIn("other.toml", self.check("--launch", "-p", CCT_PROVIDER_PROFILE=str(other)).stderr)
        other.write_text('[providers.claude]\ntype = "cli"\n')
        self.assertEqual(self.check("--launch", "-p", CCT_PROVIDER_PROFILE=str(other)).returncode, 0)

    def test_drop_in_files_of_managed_settings_are_read(self):
        folder = self.tmp / "managed" / "managed-settings.d"; folder.mkdir(parents=True)
        (folder / "10-x.json").write_text('{"apiKeyHelper": "get-key"}')
        self.assertIn("apiKeyHelper", self.check("--launch", "-p", BENCH_MANAGED_TOO=str(folder.parent)).stderr)

    def test_a_guard_in_front_of_itself_refuses_and_does_not_start_itself_again(self):
        folder = self.tmp / "bin"; folder.mkdir(); (folder / "claude").symlink_to(GUARD)
        for real in ("claude", str(folder / "claude"), GUARD):
            r = subprocess.run(["bash", GUARD, "auth", "status"], env=dict(self.env, BENCH_CLAUDE=real, PATH="%s:%s" % (folder, self.env["PATH"])),
                               capture_output=True, text=True, timeout=20)
            self.assertEqual(r.returncode, 97, real)
            self.assertIn("the guard itself", r.stderr)

    def calls(self):
        return [json.loads(l) for l in (self.tmp / "calls.jsonl").read_text().splitlines()]

    def test_the_guard_refuses_a_call_with_a_key_and_records_the_others(self):
        r = subprocess.run(["bash", GUARD, "-p", "--model", "m", "hello"], env=dict(self.env, ANTHROPIC_API_KEY="x"), capture_output=True, text=True)
        self.assertEqual(r.returncode, 97)
        self.assertNotIn("ran", r.stdout)
        r = subprocess.run(["bash", GUARD, "-p", "--model", "m", "hello"], env=self.env, capture_output=True, text=True)
        self.assertEqual(r.returncode, 0)
        start, end = self.calls()
        self.assertEqual(r.stdout, "ran --session-id %s -p --model m hello\n" % start["session"])
        self.assertEqual((start["event"], end["event"], end["exit"]), ("start", "end", 0))
        self.assertEqual(start["call"], end["call"])
        self.assertEqual(start["flags"], ["-p", "--model"])
        self.assertEqual((start["model"], start["effort"]), ("m", None))
        self.assertLessEqual(start["time"], end["time"])

    def with_a_record(self):
        """A machine with the common settings, and its run record."""
        (self.tmp / ".claude").mkdir(exist_ok=True)
        (self.tmp / ".claude" / "settings.json").write_text((HERE / "common-settings.json").read_text())
        version = self.tmp / "v"; version.write_text("#!/bin/sh\necho 2.1.358\n"); version.chmod(0o755)
        record = self.tmp / "record.json"
        subprocess.run(["python3", str(HERE / "run_manifest.py"), "make", "--arm", "cct-robust", "--out", str(record), "--calls", str(self.tmp / "calls.jsonl"), "--builder-model", "claude-sonnet-5-6",
                        "--builder-effort", "medium", "--reviewer-model", "claude-opus-5-6", "--reviewer-effort", "high", "--stand-in-model", "s",
                        "--cct-commit", "c", "--claude", str(version)], env=self.env, cwd=self.tmp, check=True)
        return record

    def test_the_guard_refuses_a_launch_at_another_effort_or_mode_and_records_what_each_one_got(self):
        record = self.with_a_record()
        clone = self.tmp / "clone"; (clone / ".claude").mkdir(parents=True)
        run = lambda *a, **more: subprocess.run(["bash", GUARD, *a], env=dict(self.env, BENCH_RECORD=str(record), **more), capture_output=True, text=True, cwd=clone)
        build = ("-p", "--permission-mode", "acceptEdits")
        self.assertEqual(run(*build).returncode, 0)
        self.assertEqual(self.calls()[0]["effective"], {"model": "claude-sonnet-5-6", "effort": "medium", "permission_mode": "acceptEdits"})
        (clone / ".claude" / "settings.local.json").write_text('{"effortLevel": "low"}')
        r = run(*build)
        self.assertEqual((r.returncode, r.stdout), (98, ""))
        self.assertIn("effort low and not medium", r.stderr)
        last = self.calls()[-1]
        self.assertEqual((last["event"], last["effective"]["effort"]), ("refused", "low"))
        (clone / ".claude" / "settings.local.json").unlink()
        self.assertEqual(run("-p", "--permission-mode", "default").returncode, 98)
        elsewhere = self.tmp / "other-calls.jsonl"                                    # one attempt, one log
        r = run(*build, "--resume", "550e8400-e29b-41d4-a716-446655440000", BENCH_CALLS=str(elsewhere))
        self.assertEqual((r.returncode, r.stdout), (98, ""))
        self.assertIn("BENCH_CALLS is not the log of this attempt", r.stderr)
        self.assertEqual({c["attempt"] for c in self.calls() if c["event"] == "start"}, {json.loads(record.read_text())["attempt"]["id"]})
        self.assertEqual(run(*build).returncode, 0)

    def test_the_guard_starts_no_model_it_cannot_write_down(self):
        ran = self.tmp / "ran"
        real = self.tmp / "counts"; real.write_text('#!/bin/sh\necho x >> "%s"\necho hi\n' % ran); real.chmod(0o755)
        for calls in ("", str(self.tmp / "no-folder" / "calls.jsonl"), str(self.tmp), "calls.jsonl", "/dev/null", "/dev/full"):
            run = lambda *a: subprocess.run(["bash", GUARD, *a], env=dict(self.env, BENCH_CLAUDE=str(real), BENCH_CALLS=calls), capture_output=True, text=True, cwd=self.tmp)
            r = run("-p", "hello")
            self.assertEqual((r.returncode, r.stdout, ran.exists()), (98, "", False), calls)
            self.assertIn("BENCH_CALLS", r.stderr)
        self.assertEqual(run("--version").returncode, 0)

    def test_the_guard_writes_no_value_of_a_flag_but_the_three(self):
        secret = "sk-made-up-123"
        subprocess.run(["bash", "-c", 'X_KEY=%s bash "$0" -p --append-system-prompt=%s; true' % (secret, secret), GUARD], env=self.env, cwd=self.tmp, capture_output=True)
        text = (self.tmp / "calls.jsonl").read_text()
        self.assertIn('"--append-system-prompt"', text)
        self.assertNotIn(secret, text)

    def test_the_guard_starts_no_model_without_a_record_but_answers_questions_about_itself(self):
        for value in ("", str(self.tmp / "not-there.json")):
            run = lambda *a: subprocess.run(["bash", GUARD, *a], env=dict(self.env, BENCH_RECORD=value), capture_output=True, text=True, cwd=self.tmp)
            self.assertEqual(run("-p", "hello").returncode, 98, value)
            self.assertEqual(run("--version").returncode, 0)
            self.assertEqual(run("auth", "status").returncode, 0)
            self.assertFalse(self.calls()[-2]["model_call"])

    def test_the_guard_keeps_a_session_that_the_call_names(self):
        r = subprocess.run(["bash", GUARD, "-p", "--resume", "abc", "go"], env=self.env, capture_output=True, text=True)
        self.assertEqual(r.stdout, "ran -p --resume abc go\n")
        self.assertEqual(self.calls()[0]["session"], "abc")

    def test_the_guard_writes_down_where_the_session_file_stood_at_the_start_and_the_end(self):
        id_ = "550e8400-e29b-41d4-a716-446655440000"
        file = self.tmp / ".claude" / "projects" / "-work" / (id_ + ".jsonl"); file.parent.mkdir(parents=True)
        file.write_text('{"a": 1}\n{"b": 2}\n')
        self.fake.write_text('#!/bin/sh\necho \'{"c": 3}\' >> "%s"\necho ran\n' % file)
        subprocess.run(["bash", GUARD, "-p", "--resume", id_, "go"], env=self.env, capture_output=True, text=True, check=True)
        start, end = self.calls()
        self.assertEqual((start["transcript"], end["transcript"]), ({"-work/%s.jsonl" % id_: 2}, {"-work/%s.jsonl" % id_: 3}))
        self.assertEqual(end["transcript_sha256"], {"-work/%s.jsonl" % id_: hashlib.sha256(file.read_bytes()).hexdigest()})
        steps = file.parent / id_ / "subagents" / "agent-1.jsonl"; steps.parent.mkdir(parents=True); steps.write_text('{"d": 4}\n')
        meta = steps.with_suffix(".meta.json"); meta.write_text('{"agentType": "review"}')
        subprocess.run(["bash", GUARD, "-p", "--resume", id_, "go"], env=self.env, capture_output=True, text=True, check=True)
        end = self.calls()[-1]
        self.assertEqual((end["transcript"]["-work/%s/subagents/agent-1.jsonl" % id_], end["sidecars_sha256"]),
                         (1, {"-work/%s/subagents/agent-1.meta.json" % id_: hashlib.sha256(meta.read_bytes()).hexdigest()}))
        subprocess.run(["bash", GUARD, "-p", "go"], env=self.env, capture_output=True, text=True, check=True)
        self.assertEqual(self.calls()[-2]["transcript"], {})                                      # a new session has no file yet

    def reads_its_input(self):
        """The fake claude keeps what it was given on standard input."""
        self.fake.write_text('#!/bin/sh\ncat > "$FAKE_GOT"\necho ran\n')
        self.env["FAKE_GOT"] = str(self.tmp / "got")
        return self.tmp / "got"

    def test_a_prompt_on_standard_input_reaches_claude_whole(self):
        got = self.reads_its_input()
        prompt = ("Build phase 1. \u00e9\u4e2d \x00 'quotes' $HOME `x`\n" * 60000).encode() + b"the last line has no newline"
        self.assertGreater(len(prompt), 2_000_000)   # far more than a pipe or an argument list holds
        (self.tmp / "prompt.md").write_bytes(prompt)
        with open(self.tmp / "prompt.md", "rb") as f:   # the driver's and the reviewer's way: claude -p < file
            r = subprocess.run(["bash", GUARD, "-p", "--output-format", "json"], env=self.env, stdin=f, capture_output=True)
        self.assertEqual((r.returncode, r.stdout), (0, b"ran\n"), r.stderr)
        self.assertEqual(got.read_bytes(), prompt)
        got.write_bytes(b"")
        r = subprocess.run(["bash", GUARD, "-p"], env=self.env, input=prompt, capture_output=True)   # through a pipe
        self.assertEqual(r.returncode, 0)
        self.assertEqual(got.read_bytes(), prompt)

    def test_an_interactive_session_keeps_its_terminal(self):
        import pty
        self.fake.write_text('#!/bin/sh\ntest -t 0 && echo terminal\nread line\necho "got $line"\n')
        main, side = pty.openpty()
        p = subprocess.Popen(["bash", GUARD, "--model", "m"], env=self.env, stdin=side, stdout=subprocess.PIPE, text=True)
        os.close(side); os.write(main, b"the request\n")
        out, _ = p.communicate(timeout=20)
        os.close(main)
        self.assertEqual(out, "terminal\ngot the request\n")

    def test_a_killed_call_is_on_record(self):
        self.fake.write_text("#!/bin/sh\nsleep 30\n")
        p = subprocess.Popen(["bash", GUARD, "-p", "long"], env=self.env)
        import time, signal
        for _ in range(100):
            if (self.tmp / "calls.jsonl").exists() and (self.tmp / "calls.jsonl").read_text().strip():
                break
            time.sleep(0.05)
        self.assertEqual([c["event"] for c in self.calls()], ["start"])  # on record before it ends
        p.send_signal(signal.SIGTERM)
        self.assertEqual(p.wait(timeout=10), 143)
        start, end = self.calls()
        self.assertEqual((end["event"], end["call"]), ("killed", start["call"]))

    def test_a_stopped_launch_leaves_nothing_running(self):
        late = self.tmp / "late"
        self.fake.write_text('#!/bin/sh\n(sleep 1; echo late >> "%s") &\nsleep 30\n' % late)
        p = subprocess.Popen(["bash", GUARD, "-p", "long"], env=self.env)
        import time, signal
        for _ in range(200):
            if (self.tmp / "calls.jsonl").exists() and (self.tmp / "calls.jsonl").read_text().strip():
                break
            time.sleep(0.05)
        time.sleep(0.3)                                                                           # the fake has started its child
        p.send_signal(signal.SIGTERM)
        self.assertEqual(p.wait(timeout=20), 143)
        time.sleep(2)
        self.assertFalse(late.exists(), "a process of the stopped launch went on writing")
        end = self.calls()[-1]
        self.assertEqual((end["event"], end["left"]), ("killed", 0))
        self.assertGreaterEqual(end["stopped"], 2)

    @unittest.skipUnless(os.path.isdir("/proc/self"), "processes that left the tree are found by their environment in /proc, which Linux has")
    def test_what_a_launch_left_running_is_stopped_before_its_end_is_written(self):
        late = self.tmp / "late"
        self.fake.write_text('#!/bin/sh\n(sleep 1; echo late >> "%s") &\nexit 0\n' % late)
        r = subprocess.run(["bash", GUARD, "-p", "short"], env=self.env, capture_output=True, text=True, timeout=30)
        time.sleep(2)
        self.assertEqual(r.returncode, 0)
        self.assertFalse(late.exists())
        end = self.calls()[-1]
        self.assertEqual((end["event"], end["left"], end["stopped"]), ("end", 0, 1))


if __name__ == "__main__":
    unittest.main()
