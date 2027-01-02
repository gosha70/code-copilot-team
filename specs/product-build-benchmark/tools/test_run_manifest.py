import argparse, hashlib, importlib.util, json, os, pathlib, tempfile, unittest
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
        self.builder = "claude-sonnet-5"
        self.claude = self.tmp / "claude-bin"; self.claude.write_text("#!/bin/sh\necho '2.1.358 (Claude Code)'\n"); self.claude.chmod(0o755)

    def record(self, arm="cct-robust", **env):
        args = argparse.Namespace(arm=arm, builder_model=self.builder, builder_effort="medium", reviewer_model="r", reviewer_effort="high",
                                  stand_in_model="s", cct_commit="c", calls=str(self.tmp / "calls.jsonl"), project=str(self.project), claude=str(self.claude))
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE_CODE_", "MAX_THINKING", "CCT_"))}
        with mock.patch.dict(os.environ, dict(clean, CLAUDE_CONFIG_DIR=str(self.config), CCT_HOME=str(self.tmp / "cct"), **env), clear=True):
            return run_manifest.make(args)

    def test_every_frozen_file_and_tool_is_hashed_the_plan_too(self):
        files = run_manifest.frozen_files()
        for name in ("plan.md", "request.md", "stand-in.md", "arms.md", "tools/effort_ledger.py", "tools/save-trees.sh", "tools/claude-guard"):
            self.assertIn(name, files)
        self.assertFalse([n for n in files if "test_" in n])

    def test_two_attempts_on_the_same_set_up_match(self):
        self.assertEqual(run_manifest.compare(self.record(), self.record()), [])

    def harness(self, **fields):
        (self.tmp / "cct").mkdir(exist_ok=True)
        (self.tmp / "cct" / "harness.json").write_text(json.dumps(dict({"cct_version": "1.0.0", "cct_sha": "abc"}, **fields)))

    def test_two_installations_at_different_times_match_and_another_commit_does_not(self):
        self.harness(installed_at="2027-01-01T00:00:00Z"); first = self.record()
        self.harness(installed_at="2027-01-02T09:30:00Z")
        self.assertEqual(run_manifest.compare(first, self.record()), [])
        self.harness(installed_at="2027-01-01T00:00:00Z", cct_sha="def")
        self.assertEqual(run_manifest.compare(first, self.record()), ["cct.harness.json"])
        (self.tmp / "cct" / "harness.json").write_text("nonsense")
        self.assertEqual(run_manifest.compare(first, self.record()), ["cct.harness.json"])

    def test_without_a_version_of_claude_code_there_is_no_record(self):
        good = self.record()
        for body in ("exit 0", "echo 2.1.358; exit 1", "echo something else"):
            self.claude.write_text("#!/bin/sh\n%s\n" % body)
            with self.assertRaises(SystemExit):
                self.record()
        self.claude = self.tmp / "not-there"
        with self.assertRaises(SystemExit):
            self.record()
        empty = dict(good, claude_code="")       # a record from elsewhere: two empty versions are no match
        self.assertEqual(run_manifest.compare(empty, empty), ["claude_code (missing)"])

    def test_the_instructions_of_an_arm_are_compared_file_by_file(self):
        before = self.record()
        for name in ("CLAUDE.md", "rules/safety.md", "skills/spec/SKILL.md", "hooks/protect.sh", "commands/shape.md", "agents/team/nested.md"):
            path = self.config / name
            path.parent.mkdir(parents=True, exist_ok=True); path.write_text("one\n")
            self.assertIn("instructions.user/" + name, run_manifest.compare(before, self.record()), name)
            there = self.record(); path.write_text("two\n")
            self.assertIn("instructions.user/" + name, run_manifest.compare(there, self.record()), name)
            path.unlink()
        (self.project / "CLAUDE.md").write_text("mine\n")
        self.assertEqual(run_manifest.compare(before, self.record()), ["instructions.project/CLAUDE.md"])
        self.assertEqual(run_manifest.compare(self.record(arm="plain"), before), [])   # other arms have other instructions
        (self.project / "CLAUDE.md").unlink()
        (self.config / "projects").mkdir(); (self.config / "projects" / "s.jsonl").write_text("{}")
        self.assertEqual(run_manifest.compare(before, self.record()), [])              # sessions are no instructions

    def test_the_model_of_a_nested_agent_file_is_read(self):
        (self.config / "agents" / "team").mkdir(); (self.config / "agents" / "team" / "x.md").write_text("---\nmodel: claude-other\n---\n")
        self.assertEqual(self.record()["agents"]["team/x.md"]["model"], "claude-other")

    PROFILE = '[providers.claude]\ntype = "cli"\ntimeout_sec = %d\n'

    def test_the_reviewer_profile_that_is_used_is_on_record(self):
        (self.tmp / "cct").mkdir(); (self.tmp / "cct" / "providers.toml").write_text(self.PROFILE % 600)
        one, two = self.tmp / "one.toml", self.tmp / "two.toml"
        one.write_text(self.PROFILE % 600); two.write_text(self.PROFILE % 60)
        reference = self.record()
        first, second = self.record(CCT_PROVIDER_PROFILE=str(one)), self.record(CCT_PROVIDER_PROFILE=str(two))
        self.assertEqual(run_manifest.compare(first, second), ["cct.providers.toml"])
        self.assertEqual(run_manifest.compare(first, reference), ["cct.variables.CCT_PROVIDER_PROFILE"])   # the same text, by another way
        self.assertEqual(run_manifest.compare(self.record(CCT_REVIEW_TIMEOUT_SEC="60"), reference), ["cct.variables.CCT_REVIEW_TIMEOUT_SEC"])

    def test_the_reviewer_profile_is_checked_against_the_decided_one(self):
        common = json.loads((run_manifest.HERE / "tools" / "common-settings.json").read_text())
        decided = (run_manifest.HERE / "tools" / "reviewer-providers.toml").read_text()
        (self.config / "settings.json").write_text(json.dumps(common))
        home = self.tmp / "cct"; home.mkdir(); file = home / "providers.toml"
        file.write_text(decided)
        self.assertEqual(self.common(arm="cct-robust", CCT_HOME=str(home)), [])
        other = self.tmp / "other.toml"; other.write_text(decided.replace("600", "60"))
        self.assertEqual(self.common(arm="cct-robust", CCT_HOME=str(home), CCT_PROVIDER_PROFILE=str(other)),
                         ["the reviewer's profile is not reviewer-providers.toml", "CCT_PROVIDER_PROFILE (set in the shell)"])
        file.unlink()
        self.assertEqual(self.common(arm="cct-robust", CCT_HOME=str(home)), ["the reviewer's profile is not reviewer-providers.toml"])
        self.assertEqual(self.common(arm="cct-light", CCT_HOME=str(home)), [])       # no second model there

    def launch(self, *flags, arm="cct-robust", at=None, record=None, **env):
        """What one launch gets and what is wrong with it, on a machine with the common settings."""
        record = dict(record or self.record(arm=arm), arm=arm)
        record["declared"] = dict(record["declared"], builder_model="claude-sonnet-5-6", reviewer_model="claude-opus-5-6")
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE_CODE_", "MAX_THINKING", "CCT_"))}
        with mock.patch.dict(os.environ, dict(clean, CLAUDE_CONFIG_DIR=str(self.config), CCT_HOME=str(self.tmp / "cct"), **dict({"BENCH_CALLS": str(self.tmp / "calls.jsonl")}, **env)), clear=True):
            return run_manifest.launch(list(flags), at or self.project, record)

    def machine(self):
        common = json.loads((run_manifest.HERE / "tools" / "common-settings.json").read_text())
        (self.config / "settings.json").write_text(json.dumps(common))
        return common

    DRIVER = ("-p", "--output-format", "json", "--verbose", "--permission-mode", "acceptEdits", "--max-turns", "80")
    REVIEW = ("-p", "--model", "claude-opus-5-6", "--effort", "high", "--output-format", "json", "--permission-mode", "plan")
    PLANNING = ("--model", "claude-sonnet-5-6", "--effort", "medium", "--permission-mode", "plan")   # plain-plan's first launch

    def test_every_kind_of_launch_gets_what_was_decided(self):
        self.machine()
        builds = {"model": "claude-sonnet-5-6", "effort": "medium", "permission_mode": "acceptEdits"}
        self.assertEqual(self.launch(*self.DRIVER), (builds, []))
        for arm in ("plain", "cct-light", "cct-robust"):
            self.assertEqual(self.launch("--model=claude-sonnet-5-6", "--effort=medium", arm=arm), (builds, []), arm)   # the mode of the settings
        self.assertEqual(self.launch(*self.REVIEW), ({"model": "claude-opus-5-6", "effort": "high", "permission_mode": "plan"}, []))
        self.assertEqual(self.launch("--model", "sonnet"), (builds, []))                        # the alias is pinned
        planning = ("--model", "claude-sonnet-5-6", "--effort", "medium", "--permission-mode", "plan")
        self.assertEqual(self.launch(*planning, arm="plain-plan")[1], [])
        self.assertEqual(self.launch(*planning, arm="plain")[1], ["permission mode plan and not acceptEdits"])

    def test_a_launch_that_gets_something_else_is_found(self):
        self.machine()
        wrong = lambda *flags, **more: self.launch(*flags, **more)[1]
        self.assertEqual(wrong(*self.DRIVER, "--effort", "low"), ["effort low and not medium"])
        self.assertEqual(wrong(*self.DRIVER, "--permission-mode", "default"), ["permission mode default and not acceptEdits"])
        self.assertEqual(wrong(*self.DRIVER, "--dangerously-skip-permissions"), ["--dangerously-skip-permissions (not decided)", "permission mode bypassPermissions and not acceptEdits"])
        self.assertEqual(wrong(*self.DRIVER, "--model", "claude-haiku-5-5"), ["model claude-haiku-5-5, which is neither the builder nor the reviewer"])
        self.assertEqual(wrong(*self.REVIEW, arm="plain"), ["model claude-opus-5-6, which is neither the builder nor the reviewer"])
        self.assertEqual(wrong(*self.REVIEW[:4], "low", *self.REVIEW[5:]), ["effort low and not high"])
        self.assertIn("effort low and not medium", wrong(*self.DRIVER, CLAUDE_CODE_EFFORT_LEVEL="low"))
        self.assertIn("effort low and not medium", wrong(*self.DRIVER, "--settings", '{"env": {"CLAUDE_CODE_EFFORT_LEVEL": "low"}}'))
        other = self.tmp / "s.json"; other.write_text('{"modelSettings": {"claude-sonnet-5-6": {"effortLevel": "low"}}}')
        self.assertIn("effort low and not medium", wrong(*self.DRIVER, "--settings=" + str(other)))

    def test_the_settings_of_the_folder_the_launch_runs_in_count(self):
        import subprocess
        self.machine()
        clone = self.tmp / "clone"; deep = clone / "app"; deep.mkdir(parents=True); subprocess.run(["git", "init", "-q", str(clone)], check=True)
        self.assertEqual(self.launch(*self.DRIVER, at=clone)[1], [])
        (clone / ".claude").mkdir(); own = clone / ".claude" / "settings.local.json"
        own.write_text('{"modelSettings": {"claude-sonnet-5-6": {"effortLevel": "low"}}}')
        for at in (clone, deep):                                                     # the product's folder is clean
            effective, wrong = self.launch(*self.DRIVER, at=at)
            self.assertEqual(effective["effort"], "low")
            self.assertEqual(wrong, ["modelSettings.claude-sonnet-5-6.effortLevel", "effort low and not medium"])
        self.assertEqual(self.launch(*self.DRIVER)[1], [])
        own.write_text('{"permissions": {"allow": ["mcp__x"]}}')
        self.assertEqual(self.launch(*self.DRIVER, at=clone)[1], ["permissions.allow"])

    def test_the_whole_permission_block_counts_at_a_launch(self):
        common = self.machine()
        folder = self.project / ".claude"; folder.mkdir(); own = folder / "settings.local.json"
        for block, named in (({"ask": ["Bash(make test)"]}, "permissions.ask (not decided)"), ({"deny": ["Bash(make test)"]}, "permissions.deny"),
                             ({"additionalDirectories": ["/"]}, "permissions.additionalDirectories (not decided)"),
                             ({"denyInsteadOfPrompting": True}, "permissions.denyInsteadOfPrompting (not decided)")):
            own.write_text(json.dumps({"permissions": block}))
            self.assertEqual(self.launch(*self.DRIVER)[1], [named])
            self.assertEqual(self.common(), [named])
        own.write_text('{"permissions": {"ask": []}}')                                # says nothing
        self.assertEqual(self.launch(*self.DRIVER)[1], [])

    def test_other_settings_that_decide_what_a_session_may_do_are_as_recorded(self):
        common = self.machine()
        hooks = {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "exit 2"}]}]}
        (self.config / "settings.json").write_text(json.dumps(dict(common, hooks=hooks)))    # CCT's own, there at the start
        record = self.record()
        self.assertEqual(self.launch(*self.DRIVER, record=record)[1], [])
        (self.project / ".claude").mkdir(); own = self.project / ".claude" / "settings.json"
        for more in (({"sandbox": {"enabled": True}}, "sandbox.enabled"), ({"disableAllHooks": True}, "disableAllHooks (not decided)"), ({"hooks": {"Stop": []}}, "hooks (not as recorded)")):
            own.write_text(json.dumps(more[0]))
            self.assertEqual(self.launch(*self.DRIVER, record=record)[1], [more[1]])

    def test_what_a_session_may_do_is_the_same_in_every_arm(self):
        common = self.machine()
        reference = self.record(arm="cct-robust")
        self.assertEqual(self.common(arm="plain-plan"), [])
        for more, named, key in (({"sandbox": {"enabled": True}}, "sandbox.enabled", "sandbox"),
                                 ({"sandbox": {"enabled": False, "filesystem": {"denyRead": ["~/x"]}}}, "sandbox.filesystem (not decided)", "sandbox"),
                                 ({"sandbox": {"enabled": False, "excludedCommands": ["make"]}}, "sandbox.excludedCommands (not decided)", "sandbox"),
                                 ({"disableAllHooks": True}, "disableAllHooks (not decided)", "disableAllHooks"),
                                 ({"agent": "x"}, "agent (not decided)", "agent"), ({"enabledPlugins": {"x@y": True}}, "enabledPlugins (not decided)", "enabledPlugins"),
                                 ({"plansDirectory": "./plans"}, "plansDirectory (not decided)", "plansDirectory")):
            (self.config / "settings.json").write_text(json.dumps(dict(common, **more)))
            self.assertEqual(self.common(arm="plain-plan"), [named])
            self.assertEqual(self.launch(*self.PLANNING, arm="plain-plan")[1], [named])
            self.assertEqual(run_manifest.compare(self.record(arm="plain-plan"), reference), ["access." + key])
        hooks = {"PreToolUse": [{"matcher": "Bash", "hooks": [{"type": "command", "command": "exit 2"}]}]}
        (self.config / "settings.json").write_text(json.dumps(dict(common, hooks=hooks)))             # only CCT brings hooks
        self.assertEqual((self.common(arm="plain-plan"), self.common(arm="cct-light", CCT_HOME=str(self.tmp / "none"))), (["hooks (not decided)"], []))
        self.assertEqual(run_manifest.compare(self.record(arm="cct-light"), reference), [])

    def test_a_flag_nobody_decided_is_refused(self):
        self.machine()
        for flag in (["--setting-sources", "user"], ["--setting-sources=user"], ["--disallowedTools", "Bash"], ["--add-dir=/"], ["--tools", "Read"],
                     ["--no-session-persistence"], ["--continue"], ["-c"], ["--fork-session"], ["--settings", "{}"], ["--mcp-config=x.json"]):
            self.assertEqual(self.launch(*self.DRIVER, *flag)[1], [flag[0].partition("=")[0] + " (not decided)"], flag)
        id_ = "550e8400-e29b-41d4-a716-446655440000"
        self.transcript(id_, "acceptEdits")
        named = ["--model", "claude-sonnet-5-6", "--effort", "medium"]
        for flag in (["--resume", id_, *named], ["--resume=" + id_, *named], ["-r", id_, *named], ["--session-id", id_], ["what -p is"], ["--", "--add-dir"]):
            self.assertEqual(self.launch(*self.DRIVER, *flag)[1], [], flag)
        for flag in (["--resume"], ["--resume", "a name"]):
            self.assertEqual(self.launch(*self.DRIVER, *flag)[1], ["--resume without the id of a session"], flag)
        self.assertEqual(self.launch("mcp", "list")[1], ["a command or a prompt before the flags (not decided)"])
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.config)}):
            self.assertEqual(run_manifest.launch(["-p", "--setting-sources", "user"], self.project, None)[1], ["--setting-sources (not decided)"])

    def test_a_credential_in_a_cct_variable_is_named_and_not_copied(self):
        secret = "sk-made-up-123"
        one = self.record(CCT_SA_JUDGE_API_KEY=secret, CCT_SOMETHING_NEW="x", CCT_REVIEW_TIMEOUT_SEC="60")
        self.assertNotIn(secret, json.dumps(one))
        self.assertEqual(one["cct"]["variables"], {"CCT_SA_JUDGE_API_KEY": "(set, value not recorded)", "CCT_SOMETHING_NEW": "(set, value not recorded)", "CCT_REVIEW_TIMEOUT_SEC": "60"})
        self.assertEqual(run_manifest.compare(one, json.loads(json.dumps(one))),                    # equal is not known
                         ["cct.variables.CCT_SA_JUDGE_API_KEY (value not recorded)", "cct.variables.CCT_SOMETHING_NEW (value not recorded)"])

    def test_another_reviewer_profile_than_the_recorded_one_is_found_at_the_launch(self):
        self.machine()
        (self.tmp / "cct").mkdir(); (self.tmp / "cct" / "providers.toml").write_text(self.PROFILE % 600)
        record = self.record()
        self.assertEqual(self.launch(*self.REVIEW, record=record)[1], [])
        other = self.tmp / "other.toml"; other.write_text(self.PROFILE % 60)
        self.assertEqual(self.launch(*self.REVIEW, record=record, CCT_PROVIDER_PROFILE=str(other))[1], ["the reviewer's profile is not the recorded one"])

    def attempt(self):
        """A finished attempt: its run record, the guard's lines and the session files. Every launch takes one minute, and
        what a session writes stands in the middle of it. Returns the record, `start`, `wrote` and `check`."""
        self.machine()
        data = self.record(); data["declared"].update(builder_model="claude-sonnet-5-6", reviewer_model="claude-opus-5-6")
        good = self.launch(*self.DRIVER)[0]
        calls, sessions = self.tmp / "calls.jsonl", self.tmp / "projects"
        at = lambda minute, second: "2027-01-01T10:%02d:%02d.000000+00:00" % (minute, second)
        def start(call="c1", minute=1, session="s1", **more):
            line = {"event": "start", "call": call, "time": at(minute, 0), "model_call": True, "effective": good, "attempt": data["attempt"]["id"], "session": session}
            return dict(line, **more)
        def wrote(*minutes, name="-work/s1.jsonl", role="assistant", model="claude-sonnet-5-6"):
            path = sessions / name; path.parent.mkdir(parents=True, exist_ok=True)
            said = {"role": role, "model": model} if role == "assistant" else {"role": role}
            lines = [{"type": "mode", "mode": "x"}] + [{"type": role, "timestamp": "2027-01-01T10:%02d:30.000Z" % m, "message": said} for m in minutes]
            path.write_text("".join(json.dumps(l) + "\n" for l in lines)); return path
        def stood(session, time, after):
            """How many lines each main file of the session had at this time, as the guard counts them: the lines
            before the first message from a later time (or from this time too, at a start)."""
            out = {}
            for path in sorted([*sessions.glob("*/%s.jsonl" % session), *sessions.glob("*/%s/subagents/*.jsonl" % session)]) if session else []:
                texts = path.read_text().splitlines()
                later = [i for i, t in enumerate(texts) if json.loads(t).get("timestamp")
                         and (run_manifest.moment(json.loads(t)["timestamp"]) > run_manifest.moment(time) if after
                              else run_manifest.moment(json.loads(t)["timestamp"]) >= run_manifest.moment(time))]
                out[str(path.relative_to(sessions))] = later[0] if later else len(texts)
            return out
        def check(*lines, end=True):
            """Every call that starts gets its end, unless the test says otherwise. A line without "transcript" gets
            the count the guard would have written."""
            done = [{"event": "end", "call": l["call"], "exit": 0, "time": l.get("time", at(0, 0)).replace(":00.", ":59.")} for l in lines if l["event"] == "start"] if end else []
            sessions_of = {l["call"]: l.get("session") for l in lines if l["event"] == "start"}
            filled = [dict(l, transcript=stood(sessions_of.get(l["call"]), l["time"], l["event"] != "start"))
                      if l["event"] in ("start", "end", "killed") and "transcript" not in l and run_manifest.moment(l.get("time")) else l
                      for l in [*lines, *done]]
            for l in filled:   # at the end the guard also hashes the lines it counted, and says what it left running
                if l["event"] in ("end", "killed"):
                    l.setdefault("left", 0)
                if l["event"] in ("end", "killed") and isinstance(l.get("transcript"), dict) and "transcript_sha256" not in l:
                    l["transcript_sha256"] = {p: hashlib.sha256(b"".join(x + b"\n" for x in (sessions / p).read_bytes().split(b"\n")[:n])).hexdigest()
                                              for p, n in l["transcript"].items()}
                    session = sessions_of.get(l["call"])
                    l.setdefault("sidecars_sha256", {str(m.relative_to(sessions)): hashlib.sha256(m.read_bytes()).hexdigest()
                                                     for m in sorted(sessions.glob("*/%s/subagents/*.meta.json" % session))} if session else {})
            calls.write_text("".join(json.dumps(l) + "\n" for l in filled))
            return run_manifest.launches_wrong(data, calls, sessions)
        return data, good, calls, sessions, start, wrote, check

    def test_the_launches_of_an_attempt_are_checked_from_the_guards_record(self):
        data, good, calls, sessions, start, wrote, check = self.attempt()
        wrote(1, 2)
        self.assertEqual(check(start(), start("c2", 2)), [])                                       # one session, taken up again
        self.assertEqual(check(start(), start("c2", 2), start("c0", 3, None, model_call=False, effective=None, attempt=None)), [])   # claude --version
        self.assertEqual(check(start(), start("c2", 2, effective=dict(good, effort="low"))), ["c2: effort low and not medium"])
        self.assertEqual(check(start(), start("c2", 2, effective=None)), ["c2: what it ran on is not on record"])
        for other in (None, "another"):
            self.assertEqual(check(start(attempt=other), start("c2", 2)), ["c1: not started under this run record"])
        record = self.tmp / "r.json"; record.write_text(json.dumps(data))
        for lines, code in (((start(),), 1), ((start(), start("c2", 2)), 0)):
            check(*lines); self.assertEqual(run_manifest.main(["launches", str(record), str(calls), str(sessions)]), code)

    def test_the_guards_record_has_to_be_whole_in_itself(self):
        data, good, calls, sessions, start, wrote, check = self.attempt()
        wrote(1)
        one, end = start(), {"event": "end", "call": "c1", "exit": 0, "time": "2027-01-01T10:01:59+00:00"}
        self.assertIn("c1: no end is on record", check(one, end=False))
        self.assertIn("c1: more than one end is on record", check(one, end, end, end=False))
        self.assertIn("c1: more than one start is on record", check(one, one))
        self.assertEqual(check(one, dict(end, event="killed"), end=False), [])
        self.assertEqual(check(one, dict(end, call="c9")), ["c9: an end without a start"])
        self.assertEqual(check(one, {"event": "refused", "call": "c9"}), [])                       # nothing ran
        self.assertEqual(check(one, start("c2", 2, None)), ["c2: which session it was is not on record"])
        self.assertIn("c1: when it ran is not on record", check(dict(one, time="soon")))
        check(one); calls.write_text(calls.read_text() + '{"event": "sta')
        self.assertEqual(run_manifest.launches_wrong(data, calls, sessions), ["line 3 of the guard's record is unreadable"])
        self.assertEqual(run_manifest.launches_wrong(data, self.tmp / "none.jsonl", sessions)[0], "the guard's record cannot be read")
        self.assertIn("no launch is on record", check())

    def test_a_launch_that_the_guards_record_lacks_is_found_in_the_session_files(self):
        data, good, calls, sessions, start, wrote, check = self.attempt()
        wrote(1, 2)                                                                                # taken up again in minute 2, written down elsewhere
        self.assertEqual(check(start()), ["s1: its session file has entries from a time without a launch, the first at 2027-01-01T10:02:30.000Z"])
        wrote(1); wrote(3, name="-work/s1/subagents/agent-1.jsonl")
        self.assertEqual(check(start()), ["s1: its session file has entries from a time without a launch, the first at 2027-01-01T10:03:30.000Z"])
        wrote(1, name="-work/s1/subagents/agent-1.jsonl"); wrote(2, name="-clone/s7.jsonl")        # a whole session
        self.assertEqual(check(start()), ["s7: a session file without a launch"])
        self.assertEqual(check(start(), start("c2", 2, "s7")), [])

    def test_every_launch_has_to_have_left_something_in_the_main_session_file(self):
        data, good, calls, sessions, start, wrote, check = self.attempt()
        main = wrote(1); wrote(1, 2, name="-work/s1/subagents/agent-1.jsonl")
        self.assertEqual(check(start(), start("c2", 2)), ["c2: it left nothing in its session file s1"])
        main.unlink()                                                                              # the subagent's file is not enough
        self.assertEqual(check(start()), ["c1: its session file s1 is missing",
                                          "s1: its session file has entries from a time without a launch, the first at 2027-01-01T10:02:30.000Z"])

    def test_one_message_is_evidence_for_one_launch_only(self):
        data, good, calls, sessions, start, wrote, check = self.attempt()
        path = sessions / "-work" / "s1.jsonl"; path.parent.mkdir(parents=True)
        path.write_text(json.dumps({"type": "assistant", "timestamp": "2027-01-01T10:01:59.500Z", "message": {"model": "claude-sonnet-5-6"}}) + "\n")
        first, second = start(), start("c2", 2, time="2027-01-01T10:02:00.300000+00:00")   # one after the other, less than a second apart
        ends = [{"event": "end", "call": "c1", "exit": 0, "time": "2027-01-01T10:01:59.700000+00:00"},
                {"event": "end", "call": "c2", "exit": 0, "time": "2027-01-01T10:02:59.000000+00:00"}]
        self.assertEqual(check(first, ends[0], second, ends[1], end=False), ["c2: it left nothing in its session file s1"])
        # what was written past every launch's stretch of the file is found, whatever time it says
        self.assertEqual(check(dict(first, transcript={}), dict(ends[0], transcript={}), end=False),
                         ["c1: it left nothing in its session file s1", "s1: its session file has lines written outside every launch, the first at 2027-01-01T10:01:59.500Z"])
        self.assertEqual(check(dict(first, transcript=None), ends[0], end=False), ["c1: where its session file stood is not on record"])

    def test_two_launches_never_claim_the_same_lines(self):
        data, good, calls, sessions, start, wrote, check = self.attempt()
        wrote(1, 1)                                                                                # two messages, lines 2 and 3
        end = lambda call, n: {"event": "end", "call": call, "exit": 0, "time": "2027-01-01T10:01:59+00:00", "transcript": {"-work/s1.jsonl": n}}
        self.assertEqual(check(start(transcript={}), start("c2", transcript={"-work/s1.jsonl": 1}), end("c1", 3), end("c2", 3), end=False),
                         ["s1: c1 and c2 claim the same lines of -work/s1.jsonl"])                 # both ran at once
        self.assertEqual(check(start(transcript={}), end("c1", 2), start("c2", transcript={"-work/s1.jsonl": 2}), end("c2", 3), end=False), [])

    def test_the_retained_session_file_is_the_one_the_guard_counted(self):
        data, good, calls, sessions, start, wrote, check = self.attempt()
        path = wrote(1, 1)
        self.assertEqual(check(start()), [])
        original = path.read_text()
        path.write_text("".join(original.splitlines(True)[:-1]))                                  # the last answer is gone
        self.assertEqual(run_manifest.launches_wrong(data, calls, sessions), ["c1: its session file -work/s1.jsonl has 2 of the 3 lines the guard counted"])
        path.write_text(original.replace('"mode": "x"', '"mode": "y"'))                            # as many lines, one of them changed
        self.assertEqual(run_manifest.launches_wrong(data, calls, sessions), ["c1: its session file -work/s1.jsonl is not as it was when the launch ended"])
        path.write_text(original + json.dumps({"type": "mode"}) + "\n")                             # what comes after is another launch's business
        self.assertEqual(run_manifest.launches_wrong(data, calls, sessions), [])

    def test_the_files_of_the_subagents_are_held_to_what_the_guard_found(self):
        data, good, calls, sessions, start, wrote, check = self.attempt()
        wrote(1); steps = wrote(1, name="-work/s1/subagents/agent-1.jsonl", model="claude-opus-5-6")
        meta = sessions / "-work" / "s1" / "subagents" / "agent-1.meta.json"; meta.write_text('{"agentType": "review"}')
        self.assertEqual(check(start()), [])
        kept = steps.read_text(); steps.unlink()                                                    # its steps gone, the effort lower
        self.assertEqual(run_manifest.launches_wrong(data, calls, sessions), ["c1: its session file -work/s1/subagents/agent-1.jsonl has 0 of the 2 lines the guard counted"])
        steps.write_text(kept); meta.write_text('{"agentType": "build"}')                          # the kind of its work changed
        self.assertEqual(run_manifest.launches_wrong(data, calls, sessions), ["c1: its file -work/s1/subagents/agent-1.meta.json is not as it was when the launch ended"])
        meta.unlink()
        self.assertEqual(run_manifest.launches_wrong(data, calls, sessions), ["c1: its file -work/s1/subagents/agent-1.meta.json is not as it was when the launch ended"])
        line = [json.loads(l) for l in calls.read_text().splitlines()]
        calls.write_text("".join(json.dumps({k: v for k, v in l.items() if k != "sidecars_sha256"}) + "\n" for l in line))
        meta.write_text('{"agentType": "review"}')
        self.assertEqual(run_manifest.launches_wrong(data, calls, sessions), ["c1: where its session file stood is not on record"])

    def test_every_entry_belongs_to_one_launch_by_its_time_and_its_line(self):
        data, good, calls, sessions, start, wrote, check = self.attempt()
        wrote(1)
        self.assertEqual(check(start()), [])
        late = sessions / "-work" / "s1" / "subagents" / "agent-9.jsonl"; late.parent.mkdir(parents=True)
        late.write_text(json.dumps({"type": "assistant", "timestamp": "2027-01-01T10:01:59.500Z", "message": {"model": "claude-opus-5-6"}}) + "\n")
        self.assertEqual(run_manifest.launches_wrong(data, calls, sessions),                       # within the second, but after the guard counted
                         ["s1: its session file has lines written outside every launch, the first at 2027-01-01T10:01:59.500Z"])
        late.unlink(); path = wrote(1, 3)                                                           # line 3 from the time of c2, in c1's lines
        c1, c2 = start(transcript={}), start("c2", 3, transcript={"-work/s1.jsonl": 3})
        ends = [{"event": "end", "call": "c1", "exit": 0, "time": "2027-01-01T10:01:59+00:00", "transcript": {"-work/s1.jsonl": 3}},
                {"event": "end", "call": "c2", "exit": 0, "time": "2027-01-01T10:03:59+00:00", "transcript": {"-work/s1.jsonl": 3}}]
        self.assertIn("s1: its session file has lines written outside every launch, the first at 2027-01-01T10:03:30.000Z", check(c1, ends[0], c2, ends[1], end=False))

    def test_an_end_says_that_nothing_of_the_launch_is_still_running(self):
        data, good, calls, sessions, start, wrote, check = self.attempt()
        wrote(1)
        end = {"event": "end", "call": "c1", "exit": 0, "time": "2027-01-01T10:01:59+00:00"}
        self.assertEqual(check(start(), dict(end, left=2), end=False), ["c1: 2 of its processes were still running after it ended"])
        self.assertEqual(check(start(), dict(end, event="killed", left=None), end=False), ["c1: whether it left processes running is not on record"])
        self.assertEqual(check(start(), dict(end, event="killed", left=0), end=False), [])

    def test_each_launch_is_answered_by_its_own_model(self):
        data, good, calls, sessions, start, wrote, check = self.attempt()
        review = {"model": "claude-opus-5-6", "effort": "high", "permission_mode": "plan"}
        wrote(1, model="claude-opus-5-6"); wrote(2, name="-work/s2.jsonl", model="claude-sonnet-5-6")   # the two swapped
        self.assertEqual(check(start(), start("c2", 2, "s2", effective=review)),
                         ["c1: answered by claude-opus-5-6 and not claude-sonnet-5-6", "c2: answered by claude-sonnet-5-6 and not claude-opus-5-6"])
        wrote(1, model="claude-sonnet-5-6-20270101"); wrote(2, name="-work/s2.jsonl", model="claude-opus-5-6")
        self.assertEqual(check(start(), start("c2", 2, "s2", effective=review)), [])
        wrote(1, 1, name="-work/s1/subagents/agent-1.jsonl", model="claude-opus-5-6")               # a subagent runs on the model its file names
        self.assertEqual(check(start(), start("c2", 2, "s2", effective=review)), [])
        wrote(1, model="<synthetic>")                                                               # written by Claude Code itself: no answer
        self.assertEqual(check(start(), start("c2", 2, "s2", effective=review)), ["c1: no answer of claude-sonnet-5-6 among its lines"])
        wrote(1, model=None)
        self.assertEqual(check(start(), start("c2", 2, "s2", effective=review)), ["c1: an answer in its session file names no model", "c1: no answer of claude-sonnet-5-6 among its lines"])
        wrote(1); wrote(2, name="-work/s2.jsonl", role="user")                                      # the reviewer was asked and never answered
        wrote(2, 2, name="-work/s1/subagents/agent-1.jsonl", model="claude-opus-5-6")               # while a subagent of the builder did, on its model
        self.assertEqual(check(start(), start("c2", 2, "s2", effective=review)), ["c2: no answer of claude-opus-5-6 among its lines",
                                                                                  "s1: its session file has entries from a time without a launch, the first at 2027-01-01T10:02:30.000Z"])

    def test_a_line_break_inside_a_message_does_not_lose_the_answer(self):
        folder = self.tmp / "p" / "-w"; folder.mkdir(parents=True)
        line = json.dumps({"type": "assistant", "message": {"role": "assistant", "id": "m1", "model": "claude-sonnet-5-6", "content": "a\u2028b\u0085c"}}, ensure_ascii=False)
        (folder / "s.jsonl").write_text(line + "\n", encoding="utf-8")
        self.assertEqual(run_manifest.observed(self.tmp / "p"), {"claude-sonnet-5-6": 1})

    def test_a_session_runs_only_in_the_modes_its_role_was_given(self):
        data, good, calls, sessions, start, wrote, check = self.attempt()
        path = wrote(1)
        def ran_in(*modes):
            lines = path.read_text().splitlines()
            path.write_text("\n".join([*(json.dumps({"type": "permission-mode", "permissionMode": m, "sessionId": "s1"}) for m in modes), lines[-1]]) + "\n")
            return check(start())
        self.assertEqual(ran_in("acceptEdits"), [])
        for mode in ("plan", "bypassPermissions", "auto"):
            self.assertEqual(ran_in("acceptEdits", mode), ["s1: its session file shows the permission mode %s, which its launches were not given" % mode], mode)

    def test_a_plain_plan_session_builds_only_after_an_approval_on_record(self):
        data, good, calls, sessions, start, wrote, check = self.attempt()
        data["arm"] = "plain-plan"
        planning = dict(good, permission_mode="plan")
        path = wrote(1)
        mode = lambda m: json.dumps({"type": "permission-mode", "permissionMode": m, "sessionId": "s1"})
        path.write_text("\n".join([mode("plan"), path.read_text().splitlines()[-1], mode("acceptEdits")]) + "\n")
        unapproved = "s1: its session went to acceptEdits at line 3 of -work/s1.jsonl without an approval of its plan on record"
        self.assertEqual(check(start(effective=good)), ["c1: a new session of plain-plan starts in plan", unapproved])
        self.assertEqual(check(start(effective=planning)), [unapproved])                           # a mode line alone proves nothing
        sent = {"event": "plan-sent", "time": "2027-01-01T10:01:30+00:00", "attempt": data["attempt"]["id"], "session": "s1", "call": "c1",
                "question": 1, "plan_sha256": "ab", "transcript": {"-work/s1.jsonl": 2}}
        approval = {"event": "approval", "time": "2027-01-01T10:01:40+00:00", "attempt": data["attempt"]["id"], "session": "s1",
                    "question": 1, "plan_sha256": "ab", "transcript": {"-work/s1.jsonl": 2}}
        self.assertEqual(check(start(effective=planning), sent, approval), [])
        for other in (dict(approval, transcript={"-work/s1.jsonl": 3}), dict(approval, session="s2"), dict(approval, attempt="another"), dict(approval, transcript=None)):
            self.assertEqual(check(start(effective=planning), sent, other), [unapproved], other)  # recorded after the switch, for another session ...
        for plan in (None, dict(sent, question=2), dict(sent, plan_sha256="cd"), dict(sent, call="c9"), dict(sent, transcript={"-work/s1.jsonl": 3})):
            lines = [start(effective=planning), *([plan] if plan else []), approval]
            self.assertEqual(check(*lines), [unapproved], plan)                                    # no plan sent, or another one
        data["arm"] = "plain"                                                                      # only plain-plan plans
        self.assertEqual(check(start(), approval)[0], "s1: its session file shows the permission mode plan, which its launches were not given")

    def showing(self, record, session, text, name, running=True):
        """A session of plain-plan that shows its plan, as Claude Code 2.1.358 writes it: its file names its plan file in
        ~/.claude/plans. With running, a launch of it runs: a start in the attempt's log and no end."""
        plan = self.config / "plans" / name; plan.parent.mkdir(exist_ok=True); plan.write_text(text)
        path = self.config / "projects" / "-work" / (session + ".jsonl"); path.parent.mkdir(parents=True, exist_ok=True)
        with open(path, "a") as f:
            f.write(json.dumps({"type": "permission-mode", "permissionMode": "plan", "sessionId": session}) + "\n")
            f.write(json.dumps({"type": "attachment", "attachment": {"type": "plan_mode", "planFilePath": str(plan), "planExists": True, "isSubAgent": False, "reminderType": "full"}}) + "\n")
            f.write(json.dumps({"type": "attachment", "attachment": {"type": "plan_mode", "planFilePath": str(plan.with_name("sub.md")), "isSubAgent": True}}) + "\n")
        if running:
            self.log({"event": "start", "call": "c-" + name, "session": session, "attempt": record["attempt"]["id"], "model_call": True})
        return plan

    def log(self, line):
        with open(self.tmp / "calls.jsonl", "a") as f:
            f.write(json.dumps(line) + "\n")

    def mailbox(self, record, *argv, answer=None):
        """Run a command of the run record tool with the attempt's mailbox; answer, if given, answers text `answer[0]`."""
        box = self.tmp / "box"; box.mkdir(exist_ok=True)
        if answer:
            (box / ("%04d.answer" % answer[0])).write_text(answer[1] + "\n")
        path = self.tmp / "record.json"; path.write_text(json.dumps(record))
        with mock.patch.dict(os.environ, {"CLAUDE_CONFIG_DIR": str(self.config), "ASK_CUSTOMER_DIR": str(box)}):
            return run_manifest.main([argv[0], str(path), *argv[1:]])

    def test_a_new_plain_plan_session_starts_in_plan_and_is_resumed_to_build_only_after_the_approval(self):
        self.machine()
        approval = run_manifest.APPROVAL
        self.assertIn(approval, (run_manifest.HERE / "customer-answers.md").read_text())          # rule 4 of the sheet
        record = dict(self.record(arm="plain-plan"), arm="plain-plan")
        record["declared"] = dict(record["declared"], builder_model="claude-sonnet-5-6")
        self.assertEqual(self.launch("--model", "claude-sonnet-5-6", "--effort", "medium", arm="plain-plan", record=record)[1], ["a new session of plain-plan starts in plan"])
        self.assertEqual(self.launch(*self.PLANNING, arm="plain-plan", record=record)[1], [])
        id_ = "550e8400-e29b-41d4-a716-446655440000"
        named = ("--resume", id_, "--model", "claude-sonnet-5-6", "--effort", "medium", "--permission-mode", "acceptEdits")
        self.transcript(id_, "plan", "acceptEdits")                                                # the mode line alone proves nothing
        self.assertEqual(self.launch(*named, arm="plain-plan", record=record)[1], ["no approval of its plan is on record for this session"])
        self.assertEqual(self.mailbox(record, "send-plan", "a name"), 1)
        self.assertEqual(self.mailbox(record, "send-plan", id_), 1)                                # no launch runs, and its file names no plan
        first = self.showing(record, id_, "the first plan\n", "first.md")
        self.assertEqual(self.mailbox(record, "send-plan", id_), 0)                                # text 1
        self.assertEqual((self.tmp / "box" / "0001.question").read_text(), "the first plan\n")
        second = self.showing(record, id_, "the second plan\n", "second.md", running=False)      # the plan is revised in another file
        self.assertEqual(self.mailbox(record, "approve", id_, "1", answer=(1, approval)), 1)      # the old plan and its reply
        self.assertEqual(self.mailbox(record, "send-plan", id_), 0)                                # text 2
        self.assertEqual(self.mailbox(record, "approve", id_, "2", answer=(2, "Please change the roles.")), 1)   # the customer corrects it
        self.assertEqual(self.mailbox(record, "approve", id_, "1"), 1)                             # and the old approval is still no use
        self.assertEqual(self.mailbox(record, "send-plan", id_), 0)                                # text 3, the plan as it stands again
        second.write_text("the second plan, changed\n")                                           # revised after it was sent
        self.assertEqual(self.mailbox(record, "approve", id_, "3", answer=(3, approval)), 1)
        second.write_text("the second plan\n")
        transcript = self.config / "projects" / "-work" / (id_ + ".jsonl"); kept = transcript.read_text()
        transcript.write_text("".join(kept.splitlines(True)[-3:]))                                 # shorter than when the plan was sent
        self.assertEqual(self.mailbox(record, "approve", id_, "3"), 1)
        transcript.write_text(kept)
        self.log({"event": "end", "call": "c-first.md", "exit": 0})                                 # the launch that showed the plan has ended
        self.assertEqual(self.mailbox(record, "approve", id_, "3"), 1)
        self.log({"event": "start", "call": "c-again", "session": id_, "attempt": record["attempt"]["id"], "model_call": True})
        self.assertEqual(self.mailbox(record, "approve", id_, "3"), 1)                             # sent in a launch that has ended
        self.assertIn("no approval of its plan is on record for this session", self.launch(*named, arm="plain-plan", record=record)[1])
        self.assertEqual(self.mailbox(record, "send-plan", id_), 0)                                # text 4, in the launch that runs
        self.assertEqual(self.mailbox(record, "approve", id_, "4", answer=(4, approval)), 0)
        line = [json.loads(l) for l in (self.tmp / "calls.jsonl").read_text().splitlines()][-1]
        self.assertEqual((line["event"], line["session"], line["question"], line["plan"], line["plan_sha256"], line["attempt"]),
                         ("approval", id_, 4, "second.md", hashlib.sha256(b"the second plan\n").hexdigest(), record["attempt"]["id"]))
        with open(transcript, "a") as f:                                                           # the operator's choice in the dialog
            f.write(json.dumps({"type": "permission-mode", "permissionMode": "acceptEdits", "sessionId": id_}) + "\n")
        self.assertEqual(self.launch(*named, arm="plain-plan", record=record)[1], [])
        self.assertEqual(self.launch(*named, arm="plain", record=dict(record, arm="plain"))[1], [])   # no plan, no approval
        other = dict(record, attempt=dict(record["attempt"], id="another"))                        # another attempt's log lines count for nothing
        self.assertEqual(self.launch(*named, arm="plain-plan", record=other)[1], ["no approval of its plan is on record for this session"])

    def transcript(self, session, *modes, folder="-work"):
        path = self.config / "projects" / folder / (session + ".jsonl"); path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("".join(json.dumps({"type": "permission-mode", "permissionMode": m, "sessionId": session}) + "\n" for m in modes))
        return path

    def test_a_resume_names_what_it_runs_on_and_keeps_the_stage_of_the_plan(self):
        self.machine()
        id_ = "550e8400-e29b-41d4-a716-446655440000"
        named = ("--resume", id_, "--model", "claude-sonnet-5-6", "--effort", "medium", "--permission-mode")
        self.transcript(id_, "plan")                                                               # plain-plan, stopped before its plan was approved
        got, wrong = self.launch("--resume", id_, arm="plain-plan")
        self.assertEqual(got["permission_mode"], "plan")                                           # Claude Code brings the session's own mode back
        self.assertIn("a resume names --model, --effort and --permission-mode", wrong)
        self.assertEqual(self.launch(*named, "acceptEdits", arm="plain-plan")[1], ["permission mode acceptEdits, but its session ended in plan",
                                                                                   "no approval of its plan is on record for this session"])
        self.assertEqual(self.launch(*named, "plan", arm="plain-plan"), ({"model": "claude-sonnet-5-6", "effort": "medium", "permission_mode": "plan"}, []))
        self.transcript(id_, "plan", "acceptEdits")                                                # after the approval
        self.assertEqual(self.launch(*named, "plan", arm="plain-plan")[1], ["permission mode plan, but its session ended in acceptEdits"])
        self.assertEqual(self.launch("-p", *named, "acceptEdits", arm="plain")[1], [])
        self.transcript(id_)                                                                       # no mode in it, or no file at all
        self.assertEqual(self.launch(*named, "acceptEdits", arm="plain")[1], ["the mode its session ended in is not on record"])
        (self.config / "projects" / "-work" / (id_ + ".jsonl")).unlink()
        self.assertEqual(self.launch(*named, "acceptEdits", arm="plain")[1], ["the mode its session ended in is not on record"])

    def test_an_attempt_has_one_log(self):
        self.machine()
        record = self.record()
        self.assertEqual(self.launch(*self.DRIVER, record=record)[1], [])
        self.assertEqual(self.launch(*self.DRIVER, record=record, BENCH_CALLS=str(self.tmp / "other.jsonl"))[1], ["BENCH_CALLS is not the log of this attempt"])
        self.assertEqual(self.launch(*self.DRIVER, record=dict(record, attempt=None))[1], ["BENCH_CALLS is not the log of this attempt"])
        again = self.record()
        self.assertNotEqual(record["attempt"]["id"], again["attempt"]["id"])
        self.assertEqual(run_manifest.compare(record, again), [])                                  # its name and its log are its own

    def test_drop_in_files_of_managed_settings_are_read(self):
        folder = self.tmp / "managed"; (folder / "managed-settings.d").mkdir(parents=True)
        (folder / "managed-settings.d" / "10-x.json").write_text('{"effortLevel": "high"}')
        with mock.patch.object(run_manifest, "MANAGED", folder):
            self.assertEqual(self.record()["model_settings"]["effortLevel"], "high")

    def automation(self, **sections):
        """An automation file as CCT's template gives it, with the decided values and what the session decides."""
        data = json.loads((run_manifest.HERE.parent.parent / "shared/templates/sdd/automation-template.json").read_text())
        for source in (run_manifest.DECIDED_AUTOMATION, {"test": {"command": "npm test"}, "setup": {"command": "npm ci"}}, sections):
            for key, value in source.items():
                data[key] = dict(data[key], **value) if isinstance(value, dict) else value
        path = self.tmp / "automation.json"; path.write_text(json.dumps(data))
        return path

    def test_the_driver_file_is_checked_against_the_decided_values(self):
        wrong = lambda **sections: run_manifest.automation_wrong(self.automation(**sections))
        self.assertEqual(wrong(), [])
        self.assertEqual(wrong(test={"command": "make check"}, branch={"name": "feature/x"}), [])       # the session's own business
        self.assertEqual(wrong(caps={"cost_usd": 25}), ["caps.cost_usd"])
        self.assertEqual(wrong(profile="unattended"), ["profile"])
        self.assertEqual(wrong(branch={"base": "main"}), ["branch.base"])
        self.assertEqual(wrong(review={"allow_same_model": {"reason": "x"}}), ["review.allow_same_model (not decided)"])
        two = run_manifest.DECIDED_AUTOMATION["review"]["reviewers"] * 2
        self.assertEqual(wrong(review={"reviewers": two}), ["review.reviewers"])
        one = run_manifest.DECIDED_AUTOMATION["review"]["reviewers"][0]
        self.assertEqual(wrong(review={"reviewers": [dict(reversed(one.items()))]}), [])               # the order of keys says nothing
        self.assertEqual(wrong(review={"reviewers": [dict(one, gating=False)]}), ["review.reviewers"])
        self.assertEqual(wrong(review={"reviewers": [dict(one, gating=1)]}), ["review.reviewers"])
        (self.tmp / "automation.json").write_text("[]")
        self.assertEqual(run_manifest.automation_wrong(self.tmp / "automation.json"), ["automation.json (unreadable)"])
        self.assertEqual(run_manifest.automation_wrong(self.tmp / "none.json"), ["none.json (unreadable)"])

    def test_the_driver_file_goes_on_record_and_is_no_input(self):
        record = self.tmp / "attempt.json"; record.write_text(json.dumps(self.record()))
        reference = self.record()
        self.assertEqual(run_manifest.main(["automation", str(self.automation()), "--into", str(record)]), 0)
        written = json.loads(record.read_text())
        self.assertEqual((written["automation"]["values"]["test"]["command"], written["automation"]["wrong"]), ("npm test", []))
        self.assertEqual(run_manifest.compare(written, reference), [])
        self.assertEqual(run_manifest.main(["automation", str(self.automation(caps={"cost_usd": 25})), "--into", str(record)]), 1)
        self.assertEqual(json.loads(record.read_text())["automation"]["wrong"], ["caps.cost_usd"])

    def test_the_decided_driver_values_are_ccts_own_but_for_the_four_of_arms_md(self):
        template = json.loads((run_manifest.HERE.parent.parent / "shared/templates/sdd/automation-template.json").read_text())
        decided = run_manifest.DECIDED_AUTOMATION
        other = {f"{s}.{k}" for s, block in decided.items() if isinstance(block, dict) for k, v in block.items() if template[s][k] != v}
        self.assertEqual(other, {"phases.max_phases", "review.diff_max_lines", "review.reviewers", "caps.cost_usd", "caps.wall_clock_sec"})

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

    def test_another_effort_of_the_reviewer_is_seen(self):
        reference = self.record()
        self.assertEqual(reference["declared"]["reviewer_effort"], "high")
        changed = json.loads(json.dumps(reference)); changed["declared"]["reviewer_effort"] = "medium"
        self.assertEqual(run_manifest.compare(changed, reference), ["declared.reviewer_effort"])
        self.assertEqual(run_manifest.compare(changed, self.record(arm="plain")), ["declared.reviewer_effort"])

    def test_the_models_that_really_answered_are_read_and_compared(self):
        sessions = self.tmp / "sessions" / "p"; sessions.mkdir(parents=True)
        def answer(i, model):
            return json.dumps({"type": "assistant", "message": {"role": "assistant", "id": i, "model": model}})
        (sessions / "a.jsonl").write_text("\n".join([answer("1", "claude-sonnet-5"), answer("1", "claude-sonnet-5"), answer("2", "claude-sonnet-5")]))
        self.assertEqual(run_manifest.observed(self.tmp / "sessions"), {"claude-sonnet-5": 2})
        (sessions / "a" / "subagents").mkdir(parents=True); (sessions / "a" / "subagents" / "agent-1.jsonl").write_text(answer("3", "claude-opus-5-6"))
        self.assertEqual((run_manifest.observed(self.tmp / "sessions"), run_manifest.observed(self.tmp / "sessions", main_only=True)),
                         ({"claude-sonnet-5": 2, "claude-opus-5-6": 1}, {"claude-sonnet-5": 2}))

    def answered(self, *models, arm="plain", main=None):
        return dict(self.record(arm=arm), observed_models={m: 3 for m in models}, observed_main_models={m: 3 for m in (models if main is None else main)})

    def test_a_finished_attempt_matches_the_reference_made_before_any_attempt(self):
        reference = self.record()
        path, frozen = self.tmp / "attempt.json", self.tmp / "reference.json"
        frozen.write_text(json.dumps(reference)); path.write_text(json.dumps(self.record()))
        sessions = self.tmp / "s"; sessions.mkdir()
        (sessions / "a.jsonl").write_text(json.dumps({"message": {"role": "assistant", "id": "1", "model": "claude-sonnet-5"}}))
        self.assertEqual(run_manifest.main(["observed", "--into", str(path), str(sessions)]), 0)
        self.assertEqual(json.loads(path.read_text())["observed_models"], {"claude-sonnet-5": 1})
        self.assertEqual(json.loads(path.read_text())["observed_main_models"], {"claude-sonnet-5": 1})
        self.assertEqual(run_manifest.main(["same", str(path), str(frozen)]), 0)
        self.assertEqual(run_manifest.main(["same", str(frozen), str(path)]), 0)
        # and a changed input is still seen on a finished attempt
        changed = dict(json.loads(path.read_text()), claude_code="other")
        self.assertEqual(run_manifest.compare(changed, reference), ["claude_code"])

    def test_the_models_that_answered_are_checked_on_their_own(self):
        wrong = run_manifest.models_wrong
        self.assertEqual(wrong(self.answered("claude-sonnet-5")), [])
        self.assertEqual(wrong(self.answered("claude-sonnet-5-20260901")), [])
        self.assertEqual(len(wrong(self.record())), 1)                               # nothing on record is no pass
        self.assertEqual(len(wrong(self.answered())), 1)
        self.assertEqual(len(wrong(self.answered("claude-opus-5"))), 2)              # the builder silent, a stranger there
        self.assertEqual(len(wrong(self.answered("claude-sonnet-5", "claude-opus-5"))), 1)
        self.assertIn("claude-sonnet-5 is declared and never answered", wrong(self.answered("claude-sonnet-50")))   # another id
        self.assertEqual(len(wrong(self.answered("claude-sonnet-5", arm="cct-robust"))), 1)   # the reviewer never answered
        self.assertEqual(wrong(self.answered("claude-sonnet-5", "r", arm="cct-robust")), [])
        self.assertEqual(wrong(self.answered("claude-sonnet-5", "r", arm="cct-robust", main=["claude-sonnet-5"])),   # r only in a subagent
                         ["r answered in no main session file, only in a subagent's"])
        self.assertEqual(wrong(dict(self.answered("claude-sonnet-5"), observed_main_models=None)), ["no answer in a main session file is on record: run `observed` again"])
        (self.config / "agents" / "plan.md").write_text("---\nmodel: opus\n---\n")
        self.assertEqual(wrong(self.answered("claude-sonnet-5", "claude-opus-5", arm="cct-light")), [])

    PINS = {"ANTHROPIC_DEFAULT_SONNET_MODEL": "claude-sonnet-5", "ANTHROPIC_DEFAULT_OPUS_MODEL": "claude-opus-5-6",
            "ANTHROPIC_DEFAULT_HAIKU_MODEL": "claude-haiku-5-5"}

    def test_an_alias_means_the_model_it_is_pinned_to(self):
        wrong = run_manifest.models_wrong
        (self.config / "settings.json").write_text(json.dumps({"env": self.PINS}))   # the build agent's file says "sonnet"
        self.assertEqual(wrong(self.answered("claude-sonnet-5", arm="cct-light")), [])
        self.assertEqual(wrong(self.answered("claude-sonnet-5", "claude-sonnet-5-6", arm="cct-light")),
                         ["claude-sonnet-5-6 answered and nothing in the set-up names it"])

    def test_the_small_model_of_claude_codes_own_helpers_is_expected_if_it_is_pinned(self):
        wrong = run_manifest.models_wrong
        self.assertEqual(len(wrong(self.answered("claude-sonnet-5", "claude-haiku-5-5"))), 1)
        (self.config / "settings.json").write_text(json.dumps({"env": self.PINS}))
        with_helper, without = self.answered("claude-sonnet-5", "claude-haiku-5-5"), self.answered("claude-sonnet-5")
        self.assertEqual(wrong(with_helper), [])
        self.assertEqual(wrong(with_helper, without), [])          # one attempt read a web page, the other did not
        self.assertEqual(len(wrong(self.answered("claude-sonnet-5", "claude-haiku-4-5"))), 1)
        self.assertEqual(len(wrong(self.answered("claude-sonnet-5", "claude-opus-5-6"))), 1)   # plain has no use for it

    def common(self, arm="plain", **env):
        clean = {k: v for k, v in os.environ.items() if not k.startswith(("ANTHROPIC_", "CLAUDE_CODE_", "MAX_THINKING", "CCT_"))}
        with mock.patch.dict(os.environ, dict(clean, CLAUDE_CONFIG_DIR=str(self.config), **env), clear=True):
            return run_manifest.common_wrong(self.project, arm)

    def test_a_machine_is_checked_against_the_common_settings(self):
        common = json.loads((run_manifest.HERE / "tools" / "common-settings.json").read_text())
        write = lambda data: (self.config / "settings.json").write_text(json.dumps(data))
        copy = lambda: json.loads(json.dumps(common))
        write(common)
        self.assertEqual(self.common(), [])
        write(dict(copy(), hooks={"Stop": []}, env=dict(common["env"], HOOK_STOP_BLOCK="false")))   # CCT's own settings stay
        self.assertEqual(self.common(arm="cct-light"), [])
        for key in common:
            less = copy(); del less[key]; write(less)
            self.assertTrue(self.common() and all(line.startswith(key) for line in self.common()), key)
        changed = copy(); changed["env"]["ANTHROPIC_DEFAULT_SONNET_MODEL"] = "claude-sonnet-5"; write(changed)
        self.assertEqual(self.common(), ["env.ANTHROPIC_DEFAULT_SONNET_MODEL"])
        changed = copy(); changed["permissions"]["allow"].append("mcp__x"); write(changed)
        self.assertEqual(self.common(), ["permissions.allow"])
        write(common)
        self.assertEqual(self.common(ANTHROPIC_MODEL="x"), ["ANTHROPIC_MODEL (set in the shell)"])
        (self.project / ".claude").mkdir(); own = self.project / ".claude" / "settings.json"
        own.write_text('{"effortLevel": "high"}')                                     # a stronger file wins
        self.assertEqual(self.common(), ["effortLevel (not decided)"])
        own.write_text("[]")
        self.assertEqual(self.common(), ["project/settings.json (unreadable)"])

    def test_a_setting_that_overrides_the_decided_model_or_effort_is_found(self):
        common = json.loads((run_manifest.HERE / "tools" / "common-settings.json").read_text())
        user, own = self.config / "settings.json", self.project / ".claude" / "settings.local.json"
        own.parent.mkdir()
        builder = common["model"]
        own.write_text(json.dumps({"modelSettings": {builder: {"effortLevel": "high"}}})); user.write_text(json.dumps(common))
        self.assertEqual(self.common(), [f"modelSettings.{builder}.effortLevel"])
        own.write_text(json.dumps({"modelSettings": {builder: {"maxEffortLevel": "low"}, "claude-x": {"effortLevel": "high"}}}))
        self.assertEqual(self.common(), [f"modelSettings.{builder}.maxEffortLevel (not decided)", "modelSettings.claude-x (not decided)"])
        two = json.loads(json.dumps(common)); two["modelSettings"]["claude-x"] = {"effortLevel": "high"}   # the project's block hides nothing
        user.write_text(json.dumps(two)); own.write_text(json.dumps({"modelSettings": common["modelSettings"]}))
        self.assertEqual(self.common(), ["modelSettings.claude-x (not decided)"])
        for more, named in (({"effortLevel": "high"}, "effortLevel"),
                            ({"maxEffortLevel": "low"}, "maxEffortLevel"), ({"alwaysThinkingEnabled": False}, "alwaysThinkingEnabled"),
                            ({"ultracode": True}, "ultracode"), ({"fallbackModel": "claude-opus-5-6"}, "fallbackModel"),
                            ({"env": {"ANTHROPIC_MODEL": "claude-opus-5-6"}}, "env.ANTHROPIC_MODEL"),
                            ({"env": {"CLAUDE_CODE_EFFORT_LEVEL": "high"}}, "env.CLAUDE_CODE_EFFORT_LEVEL"),
                            ({"env": {"MAX_THINKING_TOKENS": "1"}}, "env.MAX_THINKING_TOKENS")):
            user.write_text(json.dumps(common)); own.write_text(json.dumps(more))             # in the project's file
            self.assertEqual(self.common(), [named + " (not decided)"])
            own.write_text("{}")
            user.write_text(json.dumps(dict(common, **dict(more, env=dict(common["env"], **more.get("env", {}))))))   # in the user's
            self.assertEqual(self.common(), [named + " (not decided)"])
        user.write_text(json.dumps(common)); own.write_text('{"modelSettings": {}, "env": {"HOOK_STOP_BLOCK": "false"}, "hooks": {}}')
        self.assertEqual(self.common(), [])                                                   # nothing about a model in it

    def test_the_effort_a_model_really_gets_depends_on_the_file_it_stands_in(self):
        user, own = self.config / "settings.json", self.project / ".claude" / "settings.json"
        own.parent.mkdir()
        def gets(model, users, projects=None):
            user.write_text(json.dumps(users)); own.write_text(json.dumps(projects or {}))
            return run_manifest.effort_from_settings(run_manifest.settings_files(self.config, self.project), model)
        plain = {"effortLevel": "medium"}
        for old in ("claude-sonnet-5", "claude-sonnet-5-20260901", "claude-opus-5", "claude-fable-5-1"):
            self.assertEqual(gets(old, plain), "medium", old)
        for new in ("claude-sonnet-5-5", "claude-sonnet-5-6", "claude-opus-5-6", "claude-haiku-5-5", "claude-fable-5-2", "claude-sonnet-6"):
            self.assertIsNone(gets(new, plain), new)                         # ignored in the user's file
            self.assertEqual(gets(new, {}, plain), "medium", new)            # followed in the project's
            self.assertEqual(gets(new, {"modelSettings": {new: plain}}), "medium", new)
        self.assertEqual(gets("claude-sonnet-5", {"effortLevel": "low", "modelSettings": {"claude-sonnet-5": plain}}), "medium")
        self.assertEqual(gets("claude-sonnet-5", {"modelSettings": {"claude-sonnet-5": plain}}, {"effortLevel": "high"}), "high")

    def test_two_arms_with_the_same_key_in_another_file_are_told_apart(self):
        user, own = self.config / "settings.json", self.project / ".claude" / "settings.json"
        own.parent.mkdir()
        self.builder = "claude-sonnet-5-6"
        user.write_text('{"effortLevel": "medium"}'); own.write_text("{}"); first = self.record(arm="plain")
        user.write_text("{}"); own.write_text('{"effortLevel": "medium"}'); other = self.record()
        self.assertEqual(run_manifest.compare(first, other), ["effort_from_settings.claude-sonnet-5-6"])

    def test_a_decided_effort_that_the_builder_ignores_is_found(self):
        common = json.loads((run_manifest.HERE / "tools" / "common-settings.json").read_text())
        folder = self.tmp / "bench"; (folder / "tools").mkdir(parents=True)
        def check(decided):
            (folder / "tools" / "common-settings.json").write_text(json.dumps(decided))
            (self.config / "settings.json").write_text(json.dumps(decided))
            with mock.patch.object(run_manifest, "HERE", folder):
                return self.common()
        new = {k: v for k, v in dict(common, model="claude-sonnet-5-6").items() if k not in ("effortLevel", "modelSettings")}
        self.assertEqual(check(dict(new, effortLevel="medium")), ["claude-sonnet-5-6 gets no effort from these settings"])
        self.assertEqual(check(dict(new, modelSettings={"claude-sonnet-5-6": {"effortLevel": "medium"}})), [])

    def test_a_per_model_setting_that_is_decided_is_compared_inside(self):
        decided = {"modelSettings": {"m": {"effortLevel": "medium"}}}
        extra = run_manifest.not_decided
        self.assertEqual(extra(decided, decided), [])
        self.assertEqual(extra({"modelSettings": {"m": {"effortLevel": "medium", "maxEffortLevel": "low"}, "n": {"effortLevel": "high"}}}, decided),
                         ["modelSettings.m.maxEffortLevel", "modelSettings.n"])

    def test_the_common_rules_are_those_of_ccts_balanced_tier(self):
        common = json.loads((run_manifest.HERE / "tools" / "common-settings.json").read_text())["permissions"]
        tier = json.loads((run_manifest.HERE.parent.parent / "adapters/claude-code/permissions/balanced.json").read_text())["permissions"]
        self.assertEqual((common["allow"], common["deny"]), (tier["allow"], tier["deny"]))

    def test_two_attempts_of_one_arm_must_be_answered_by_the_same_models(self):
        a = self.answered("claude-sonnet-5", "r", arm="cct-robust")
        self.assertEqual(run_manifest.models_wrong(a, dict(a, observed_models={"claude-sonnet-5": 90, "r": 1})), [])
        self.assertEqual(len(run_manifest.models_wrong(a, dict(a, observed_models={"claude-sonnet-5": 90}))), 1)
        self.assertEqual(len(run_manifest.models_wrong(a, self.answered("claude-sonnet-5"))), 1)

    def test_what_claude_code_writes_itself_is_no_answer_of_a_model(self):
        sessions = self.tmp / "s"; sessions.mkdir()
        (sessions / "a.jsonl").write_text(json.dumps({"message": {"role": "assistant", "id": "1", "model": "<synthetic>"}}))
        self.assertEqual(run_manifest.observed(sessions), {})

    def permissions(self, arm, **block):
        (self.config / "settings.json").write_text(json.dumps({"permissions": block, "hooks": {} if arm == "plain" else {"Stop": []}}))
        return self.record(arm=arm)

    def test_different_permissions_are_seen_across_arms(self):
        same = dict(defaultMode="dontAsk", allow=["Bash", "Read"], deny=["Bash(sudo:*)"])
        plain = self.permissions("plain", **same)
        compare = lambda **changed: run_manifest.compare(plain, self.permissions("cct-robust", **dict(same, **changed)))
        self.assertEqual(compare(), [])                                              # the hooks differ, the permissions do not
        self.assertEqual(compare(allow=["Read", "Bash", "Read"]), [])                # order and repetition do not matter
        self.assertEqual(compare(allow=["Read"]), ["permissions.allow"])
        self.assertEqual(compare(deny=[]), ["permissions.deny"])
        self.assertEqual(compare(defaultMode="bypassPermissions"), ["permissions.defaultMode"])
        self.assertEqual(compare(ask=["Bash"]), ["permissions.ask"])
        self.assertEqual(compare(disableBypassPermissionsMode="disable"), ["permissions.disableBypassPermissionsMode"])

    def chosen(self, arm, project=None, **settings):
        (self.config / "settings.json").write_text(json.dumps(dict(settings, hooks={} if arm == "plain" else {"Stop": []})))
        own = self.project / ".claude" / "settings.json"
        own.parent.mkdir(exist_ok=True)
        own.write_text(json.dumps(project or {}))
        return self.record(arm=arm)

    def test_another_model_or_effort_in_the_settings_is_seen_across_arms(self):
        same = dict(model="claude-sonnet-5", effortLevel="medium", env={"HOOK_STOP_BLOCK": "false"})
        reference = self.chosen("cct-robust", **same)
        compare = lambda **changed: run_manifest.compare(self.chosen("plain", **dict(same, **changed)), reference)
        self.assertEqual(compare(), [])
        self.assertEqual(compare(env={}), [])                                        # this variable chooses no model
        self.assertEqual(compare(model="claude-opus-5"), ["model_settings.model"])
        self.assertEqual(compare(effortLevel="high"), ["effort_from_settings.claude-sonnet-5", "model_settings.effortLevel"])
        self.assertEqual(compare(effortLevel=None), ["effort_from_settings.claude-sonnet-5", "model_settings.effortLevel"])
        self.assertEqual(compare(alwaysThinkingEnabled=True), ["model_settings.alwaysThinkingEnabled"])
        self.assertEqual(compare(fallbackModel="claude-opus-5"), ["model_settings.fallbackModel"])
        for name in ("ANTHROPIC_MODEL", "ANTHROPIC_DEFAULT_FABLE_MODEL", "CLAUDE_CODE_EFFORT_LEVEL", "CLAUDE_CODE_SUBAGENT_MODEL_FORCE", "MAX_THINKING_TOKENS"):
            self.assertEqual(compare(env={name: "x"}), ["model_settings.env." + name])
            self.assertEqual(run_manifest.compare(self.record(arm="plain", **{name: "x"}), self.record()), ["model_variables." + name])

    def test_the_setting_that_wins_is_compared_whichever_file_it_stands_in(self):
        reference = self.chosen("cct-robust", model="claude-sonnet-5", effortLevel="medium")
        plain = self.chosen("plain", project={"model": "claude-sonnet-5", "effortLevel": "medium"}, model="claude-opus-5")
        self.assertEqual(run_manifest.compare(plain, reference), [])
        plain = self.chosen("plain", project={"model": "claude-opus-5"}, model="claude-sonnet-5", effortLevel="medium")
        self.assertEqual(run_manifest.compare(plain, reference), ["model_settings.model"])

    def test_model_settings_that_cannot_be_read_or_are_missing_never_match(self):
        (self.config / "settings.json").write_text('{"env": ["ANTHROPIC_MODEL=x"]}')
        self.assertIn("model_settings (unreadable)", run_manifest.compare(self.record(arm="plain"), self.record()))
        (self.config / "settings.json").write_text("{}")
        old, older = self.record(arm="plain"), self.record()
        del old["model_settings"], older["model_settings"]
        self.assertEqual(run_manifest.compare(old, older), ["model_settings (missing)"])

    def test_a_projects_own_permissions_count(self):
        plain = self.permissions("plain", allow=["Read"])
        robust = self.permissions("cct-robust", allow=["Read"])
        self.assertEqual(run_manifest.compare(plain, robust), [])
        (self.project / ".claude").mkdir(); (self.project / ".claude" / "settings.json").write_text('{"permissions": {"allow": ["Bash"], "defaultMode": "plan"}}')
        self.assertEqual(run_manifest.compare(plain, self.record()), ["permissions.allow", "permissions.defaultMode"])

    def test_permissions_that_cannot_be_read_or_are_missing_never_match(self):
        for text in ("not json", "[]", '{"permissions": {"allow": "Bash"}}', '{"permissions": ["Bash"]}'):
            (self.config / "settings.json").write_text(text)
            for other in ("plain", "cct-robust"):
                self.assertIn("permissions (unreadable)", run_manifest.compare(self.record(arm="plain"), self.record(arm=other)), text)
        (self.config / "settings.json").write_text("{}")
        old = self.record(arm="plain"); del old["permissions"]
        older = self.record(); del older["permissions"]
        self.assertEqual(run_manifest.compare(old, older), ["permissions (missing)"])

    def test_the_same_set_up_in_another_folder_matches(self):
        before = self.record()
        import shutil
        moved = self.tmp / "elsewhere"; shutil.copytree(self.config, moved / "claude"); shutil.copytree(self.project, moved / "product")
        self.config, self.project = moved / "claude", moved / "product"
        self.assertEqual(run_manifest.compare(before, self.record()), [])

    def test_same_as_a_command(self):
        (self.tmp / "a").write_text('{"claude_code": "1.0", "x": 1, "made_at": "1"}')
        (self.tmp / "b").write_text('{"claude_code": "1.0", "x": 1, "made_at": "2"}'); (self.tmp / "c").write_text('{"claude_code": "1.0", "x": 2}')
        self.assertEqual(run_manifest.main(["same", str(self.tmp / "a"), str(self.tmp / "b")]), 0)
        self.assertEqual(run_manifest.main(["same", str(self.tmp / "a"), str(self.tmp / "c")]), 1)


if __name__ == "__main__":
    unittest.main()
