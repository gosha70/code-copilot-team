"""#571: one Studio view as one HTML file. What may be in it, what the page
is made of, that its figures are the API's, and how the command fails."""

from __future__ import annotations

import io
import json
import stat
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from dataclasses import replace
from datetime import datetime, timezone
from html.parser import HTMLParser
from pathlib import Path
from unittest import mock

from session_analytics import constants as C
from session_analytics import routing_calibration, routing_evidence, snapshot
from session_analytics.api import auto_build, dashboard
from session_analytics.cli import main
from session_analytics.config import NoiseConfig, load_config
from session_analytics.ingest.redaction import OutboundPolicy
from session_analytics.mcp import tools
from session_analytics.relational.db import Database, apply_ddl
from session_analytics.snapshot import Options, SnapshotError, page, views
from session_analytics.tests import canary as K
from session_analytics.tests import test_auto_build_runs as R
from session_analytics.tests import test_routing_evidence as E
from session_analytics.tests.support import RegistryResetTestCase, packaged_config

NOW = datetime(2026, 12, 20, 12, 0, tzinfo=timezone.utc)
NO_NOISE = NoiseConfig(min_turns=0, min_duration_seconds=0, path_patterns=())
HOSTILE = "</pre></script><script>alert(1)</script><img src=x onerror=alert(1)>&quot;"


class _Page(HTMLParser):
    """The elements of a page, and the text of its JSON block."""

    def __init__(self, text: str) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict]] = []
        self._in_data = False
        self._data = ""
        self.feed(text)
        self.close()

    def handle_starttag(self, tag, attrs):
        self.tags.append((tag, dict(attrs)))
        self._in_data = self._in_data or dict(attrs).get("id") == page.DATA_ID

    def handle_endtag(self, tag):
        if tag == "pre":
            self._in_data = False

    def handle_data(self, data):
        if self._in_data:
            self._data += data

    @property
    def document(self) -> dict:
        return json.loads(self._data)


def assert_inert(test: unittest.TestCase, text: str) -> _Page:
    """SC-005: no script, nothing fetched, no link but an https pull request."""
    parsed = _Page(text)
    names = {t for t, _ in parsed.tags}
    test.assertEqual(names & {"script", "img", "link", "iframe", "object", "embed", "form", "base", "svg"}, set())
    for name, attrs in parsed.tags:
        test.assertNotIn("src", attrs)
        test.assertFalse([a for a in attrs if a.startswith("on")], f"{name} has a handler")
        if "href" in attrs:
            test.assertEqual(name, "a")
            test.assertTrue(attrs["href"].startswith("https://"), attrs["href"])
    policies = [a["content"] for t, a in parsed.tags if t == "meta" and a.get("http-equiv") == "Content-Security-Policy"]
    test.assertEqual(policies, [page.CSP])
    test.assertNotIn("url(", text)
    test.assertNotIn("@import", text)
    return parsed


class ThePick(unittest.TestCase):
    def test_a_field_that_is_not_listed_is_left_out(self) -> None:
        self.assertEqual(views.pick({"a": 1, "new": "secret"}, {"a": views.LEAF}), {"a": 1})

    def test_a_listed_field_that_is_missing_or_nested_is_an_error(self) -> None:
        for value in ({}, {"a": {"b": 1}}, {"a": [{"b": 1}]}):
            with self.subTest(value=value), self.assertRaises(SnapshotError):
                views.pick(value, {"a": views.LEAF})
        self.assertEqual(views.pick({}, {"a": views.Opt(views.LEAF)}), {})


class TheLocations(unittest.TestCase):
    def test_store_paths_and_top_level_roots_are_all_collected(self) -> None:
        import os

        from session_analytics import snapshot as snap

        tmp = Path(tempfile.mkdtemp(prefix="cct-snap-loc-"))
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(tmp)
        cfg = replace(
            load_config(dsn="sqlite:///:memory:"),
            dsn="SQLITE:///rel/store.db",
            benchmark_runs_root="/data",
            routing_calibration={"root": "/cal"},
            routing_evidence_roots=("/ev",),
            auto_build=replace(load_config(dsn="sqlite:///:memory:").auto_build, ledger_root="/led"),
        )
        abspath = str(Path(os.path.abspath("rel/store.db")))
        locs = snap._locations(cfg)
        for want in (
            "SQLITE:///rel/store.db", "rel/store.db", abspath, str(Path(abspath).resolve()),
            "/data", "/cal", "/ev", "/led",
        ):
            self.assertIn(want, locs)
        self.assertNotIn("/", locs)

    def test_path_redaction_resolves_symlinks_before_dotdot(self) -> None:
        import os

        from session_analytics import snapshot as snap

        base = Path(tempfile.mkdtemp(prefix="cct-snap-loc-link-"))
        (base / "real" / "sub").mkdir(parents=True)
        (base / "link").symlink_to(base / "real" / "sub")
        dsn_path = f"{base}/link/../store.db"
        cfg = replace(load_config(dsn="sqlite:///:memory:"), dsn=f"sqlite:///{dsn_path}")
        physical = str(Path(os.path.realpath(dsn_path)))
        self.assertIn(physical, snap._locations(cfg))
        cleaned = snap._clean(
            f"store {physical}/side and {dsn_path}", [], tuple(snap._path_patterns(cfg)))
        self.assertNotIn(physical, cleaned)
        self.assertNotIn(dsn_path, cleaned)


    def test_other_home_forms_are_shortened(self) -> None:
        from session_analytics import snapshot as sn

        text = "/mnt/c/Users/winalice/proj file:///home/urlbob/proj /data/home/carol/proj C:\\Users\\Dave Smith\\proj"
        self.assertEqual(sn._clean(text, []), "~/proj ~/proj ~/proj ~\\proj")

    def test_store_path_boundary_covers_sidecars_and_sentence_periods(self) -> None:
        from session_analytics import snapshot as sn

        pattern = sn._path_pattern("/srv/cct/sa.db", True)
        text = "cannot read /srv/cct/sa.db-journal and open /srv/cct/sa.db."
        self.assertEqual(pattern.sub("[REDACTED]", text), "cannot read [REDACTED] and open [REDACTED].")
        self.assertEqual(pattern.sub("[REDACTED]", "/srv/cct/sa.db.bak"), "/srv/cct/sa.db.bak")

    def test_postgres_dsn_is_redacted_before_path_substitution(self) -> None:
        from session_analytics import snapshot as snap

        cfg = replace(
            load_config(dsn="sqlite:///:memory:"),
            dsn="postgresql://user:sup3rs3cret@/db?host=/srv/run",
            routing_evidence_roots=("/srv/run",),
        )
        text = "dsn postgresql://user:sup3rs3cret@/db?host=/srv/run under /srv/run/file"
        cleaned = snap._clean(text, [cfg.dsn], tuple(snap._path_patterns(cfg)))
        self.assertNotIn("sup3rs3cret", cleaned)
        self.assertNotIn(cfg.dsn, cleaned)
        self.assertNotIn("/srv/run", cleaned)

    def test_database_filename_and_tilde_root_are_scrubbed(self) -> None:
        from session_analytics import snapshot as snap

        cfg = replace(
            load_config(dsn="sqlite:///:memory:"),
            dsn="sqlite:///example.db",
            routing_evidence_roots=("~/evidence",),
        )
        expanded = str(Path.home() / "evidence")
        text = f"bare example.db and example.db.bak and ~/evidence/x and {expanded}/y"
        cleaned = snap._clean(text, [cfg.dsn], tuple(snap._path_patterns(cfg)))
        self.assertNotIn("example.db ", cleaned)
        self.assertIn("example.db.bak", cleaned)
        self.assertNotIn("~/evidence", cleaned)
        self.assertNotIn(expanded, cleaned)


class _Built(RegistryResetTestCase):
    def build(self, db, cfg, view, **opts):
        made = snapshot.build(db, cfg, view, Options(**opts), now=NOW)
        return made, assert_inert(self, made.html)


class Sessions(_Built):
    def corpus(self, body, **config):
        dsn = self.sqlite_dsn()
        with K.corpus() as (source, project), K.user_config(
            # Globally too: a planted project path no longer names the project.
            K.config_for(project, project_mode=C.REDACT_NONE, global_mode=C.REDACT_NONE)
        ):
            sid = K.ingest_corpus(dsn, source)
            db = Database.connect(dsn)
            try:
                # The corpus lives in a temp dir, which the noise rule leaves out.
                cfg = replace(load_config(dsn=dsn), noise=NO_NOISE)
                return body(db, cfg, sid)
            finally:
                db.close()

    def test_the_figures_are_the_apis_and_the_bytes_are_stable(self) -> None:
        def body(db, cfg, sid):
            made, parsed = self.build(db, cfg, C.SNAPSHOT_SESSIONS)
            listed = parsed.document["data"]["sessions"]
            api = tools.search_sessions(db, limit=50, noise=cfg.noise, idle_cutoff_seconds=cfg.idle_cutoff_seconds)
            self.assertEqual([s["id"] for s in listed], [sid])
            for name in set(listed[0]) - {"project_path"}:
                self.assertEqual(listed[0][name], json.loads(json.dumps(api[0][name] if name != "cost_coverage" else {
                    k: api[0][name][k] for k in listed[0][name]})), name)
            self.assertEqual(made.html, self.build(db, cfg, C.SNAPSHOT_SESSIONS)[0].html)
            _, one = self.build(db, cfg, C.SNAPSHOT_SESSIONS, id=str(sid))
            detail = tools.get_session_details(db, sid, idle_cutoff_seconds=cfg.idle_cutoff_seconds)
            turns = one.document["data"]["session"]["turns"]
            self.assertEqual([t["latency_seconds"] for t in turns], [t["latency_seconds"] for t in detail["turns"]])
            self.assertNotIn("content_preview", turns[0])

        self.corpus(body)

    def test_planted_values_do_not_reach_the_file(self) -> None:
        secret = "ghp_" + "A1b2C3d4E5" * 4
        root = "/srv/planted-evidence-root/sets"

        def body(db, cfg, sid):
            planted = (f"{Path.home()}/code {secret} {cfg.dsn} {root}/a {HOSTILE} "
                       f"/Users/alice/proj /home/bob/x C:\\Users\\carol\\y")
            for table, columns in {
                "copilot_session": ("project_path", "model", "phase", "developer_id", "cli_version", "cct_version"),
                "copilot_turn": ("content_preview", "role", "slash_command"),
                "copilot_tool_call": ("tool_name", "tool_name_raw", "input_preview"),
                "copilot_error": ("error_type", "error_message", "tool_name"),
            }.items():
                for column in columns:
                    db.execute(f"UPDATE {table} SET {column} = ?", (f"{column}-mark {planted}",))
            db.commit()
            cfg = replace(cfg, routing_evidence_roots=(root,))
            for opts in ({}, {"id": str(sid)}, {"id": str(sid), "with_text": True}):
                with self.subTest(opts=opts):
                    made, _ = self.build(db, cfg, C.SNAPSHOT_SESSIONS, **opts)
                    for value in (str(Path.home()), secret, cfg.dsn, cfg.dsn.split(":", 1)[1].lstrip("/"), root,
                                  "alice", "bob", "carol"):
                        self.assertNotIn(value, made.html)
                    for never in ("developer_id", "input_preview", "error_message", "error_type", "slash_command", "tool_name_raw"):
                        self.assertNotIn(f"{never}-mark", made.html)
                    self.assertEqual("content_preview-mark" in made.html, bool(opts.get("with_text")))
                    self.assertIn("project_path-mark", made.html)  # the plant was there to be seen
                    self.assertIn("~/proj ~/x ~\\y", made.html.replace("\\\\", "\\"))

        self.corpus(body)

    def test_a_session_committed_after_the_policy_read_is_not_exported(self) -> None:
        from session_analytics.config import ProjectOverride

        def body(db, cfg, sid):
            db.execute("PRAGMA journal_mode=WAL")
            db.commit()
            opted_out_cfg = replace(
                cfg,
                projects={"/work/secret": ProjectOverride(ingest=C.INGEST_OFF)},
            )
            real_load = OutboundPolicy.load.__func__
            dsn = cfg.dsn

            def racing_load(cls, db_arg, cfg_arg=None, *, session_id=None):
                policy = real_load(cls, db_arg, cfg_arg, session_id=session_id)
                other = Database.connect(dsn)
                try:
                    other.execute(
                        "INSERT INTO copilot_session (copilot, session_id, project_path, started_at) "
                        "VALUES (?, ?, ?, ?)",
                        (C.COPILOT_CLAUDE_CODE, "late-opted-out", "/work/secret",
                         "2030-01-01T00:00:00Z"),
                    )
                    other.commit()
                finally:
                    other.close()
                return policy

            with mock.patch.object(OutboundPolicy, "load", classmethod(racing_load)):
                made, parsed = self.build(db, opted_out_cfg, C.SNAPSHOT_SESSIONS)
            data = parsed.document["data"]
            self.assertEqual([s["id"] for s in data["sessions"]], [sid])
            self.assertEqual((data["shown"], data["total"]), (1, 1))
            self.assertNotIn("late-opted-out", made.html)
            self.assertTrue(made.summary.startswith("export: sessions snapshot: 0 session"), made.summary)

        self.corpus(body)

    def test_keys_are_cleaned_too_and_other_text_is_kept(self) -> None:
        from session_analytics import snapshot
        self.assertEqual(
            snapshot._clean({"/Users/alice/a": ["/home/bob", "https://x.example/home/page", "~/mine"]}, []),
            {"~/a": ["~", "https://x.example/home/page", "~/mine"]},
        )

    def test_the_limit_is_applied_after_the_opted_out_sessions_are_left_out(self) -> None:
        def body(db, cfg, sid):
            for i in range(4):
                db.execute(
                    "INSERT INTO copilot_session (copilot, session_id, project_path, started_at) VALUES (?, ?, ?, ?)",
                    (C.COPILOT_CLAUDE_CODE, f"extra-{i}", f"/work/p{i}", f"2030-01-0{i + 1}T00:00:00Z"),
                )
            db.commit()
            newest = int(db.query_one("SELECT MAX(id) FROM copilot_session")[0])
            policy = OutboundPolicy(skip_ids=frozenset({newest}))
            view = views.sessions(db, cfg, policy, Options(limit=2), NOW)
            self.assertEqual([s["id"] for s in view.data["sessions"]], [newest - 1, newest - 2])
            self.assertEqual((view.data["shown"], view.data["total"], view.left_out), (2, 4, 1))
            self.assertIn("Showing 2 of 4", page.sessions(view.data))
            with self.assertRaisesRegex(SnapshotError, "opted out"):
                views.sessions(db, cfg, policy, Options(id=str(newest)), NOW)

        self.corpus(body)


class Runs(R._Ledgers, _Built):
    def setUp(self) -> None:
        super().setUp()
        with packaged_config():
            self.full = replace(load_config(dsn=self.dsn), auto_build=self.cfg)

    def test_the_figures_are_the_apis_without_the_error_text(self) -> None:
        made, parsed = self.build(self.db, self.full, C.SNAPSHOT_RUNS)
        data, api = parsed.document["data"], auto_build.list_runs(self.db, self.cfg, now=NOW)
        self.assertEqual([r["key"] for r in data["runs"]], [r["key"] for r in api["runs"]])
        self.assertEqual([r["cost"] for r in data["runs"]], [r["cost"] for r in api["runs"]])
        self.assertEqual(data["summary"]["by_outcome"], api["summary"]["by_outcome"])
        self.assertIn("provider_unavailable", made.html)
        one, _ = self.build(self.db, self.full, C.SNAPSHOT_RUNS, id=R.TERMINATED_KEY)
        self.assertIn("artifact_skipped", one.html)
        for text in ("failed (exit 1)", "termination commit failed", "Triage report", str(self.root)):
            self.assertNotIn(text, made.html + one.html)

    def test_a_field_studio_gains_stays_out(self) -> None:
        real = auto_build.list_runs

        def grown(*args, **kwargs):
            payload = real(*args, **kwargs)
            for run in payload["runs"]:
                run["new_field"] = "published-by-default"
                run["phases"]["items"] = [{**p, "log": "published-by-default"} for p in run["phases"]["items"]]
            return payload

        with mock.patch.object(auto_build, "list_runs", grown):
            self.assertNotIn("published-by-default", self.build(self.db, self.full, C.SNAPSHOT_RUNS)[0].html)

    def test_only_an_https_pull_request_is_a_link(self) -> None:
        state = self.root / C.AUTO_BUILD_LIVE_DIR / "team-developer-aliases" / C.LEDGER_STATE_FILE
        for url, linked in (("https://github.com/o/r/pull/331", 1), ("javascript:alert(1)", 0)):
            state.write_text(json.dumps(R._state(R.LANDED_KEY, pr={"number": 331, "url": url})), encoding="utf-8")
            made, parsed = self.build(self.db, self.full, C.SNAPSHOT_RUNS)
            self.assertEqual(sum(t == "a" for t, _ in parsed.tags), linked)
            self.assertIn("#331", made.html)

    def test_a_relative_runs_root_keeps_renderer_identifiers_intact(self) -> None:
        from session_analytics import snapshot as snap

        cfg = replace(self.full, benchmark_runs_root="runs")
        made, parsed = self.build(self.db, cfg, C.SNAPSHOT_RUNS)
        self.assertEqual(parsed.document["snapshot"]["view"], "runs")
        self.assertIn("runs", parsed.document["data"])
        self.assertIn("View: runs", made.html)
        cleaned = snap._clean(
            {"runs": "runs/run-a", "view": "runs"}, [], tuple(snap._path_patterns(cfg)))
        self.assertEqual(cleaned, {"runs": "[REDACTED]/run-a", "view": "runs"})

    def test_a_relative_sqlite_file_named_like_the_view_keeps_identifiers_intact(self) -> None:
        cfg = replace(self.full, dsn="sqlite:///runs")
        made, parsed = self.build(self.db, cfg, C.SNAPSHOT_RUNS)
        self.assertEqual(parsed.document["snapshot"]["view"], "runs")
        self.assertIn("runs", parsed.document["data"])
        self.assertIn("View: runs", made.html)

    def test_data_key_labels_are_scrubbed_and_collisions_keep_their_figures(self) -> None:
        with packaged_config():
            cfg = replace(load_config(dsn="sqlite:///:memory:"), routing_evidence_roots=("/srv/evidence",))
        picked = views.pick(
            {"total": 2, "live": 0, "no_outcome": 0, "unlabelled": 1,
             "by_outcome": {"/srv/evidence/a": 1, "/srv/evidence/b": 2},
             "by_verdict": {"PASS": 1}},
            views.RUN_SUMMARY,
        )
        with snapshot._path_scope(cfg):
            cleaned = snapshot._clean(picked, [])
        labels = cleaned["by_outcome"]
        self.assertEqual(sorted(labels.values()), [1, 2])
        self.assertEqual(len(set(labels)), 2)
        self.assertTrue(all("/srv/evidence" not in k for k in labels), labels)

    def test_a_linked_ledger_cannot_bypass_the_opt_out_check(self) -> None:
        import shutil

        opted = Path(tempfile.mkdtemp(prefix="cct-opted-"))
        self.addCleanup(shutil.rmtree, opted, True)
        target = R._write_ledger(
            opted / "root", C.AUTO_BUILD_LIVE_DIR, "linked-run", R._state("55555-666666666"))
        link = self.root / C.AUTO_BUILD_LIVE_DIR / "linked-out"
        link.symlink_to(target, target_is_directory=True)
        with K.user_config(K.config_for(opted.resolve(), ingest_off=True)):
            cfg = replace(load_config(dsn=self.dsn), auto_build=self.cfg)
        with self.assertRaisesRegex(SnapshotError, "opted out"):
            snapshot.build(self.db, cfg, C.SNAPSHOT_RUNS, Options(), now=NOW)

    def test_out_guard_rejects_a_linked_ledger_input(self) -> None:
        import shutil

        target_root = Path(tempfile.mkdtemp(prefix="cct-linked-ledger-"))
        self.addCleanup(shutil.rmtree, target_root, True)
        target = R._write_ledger(
            target_root / "root", C.AUTO_BUILD_LIVE_DIR, "linked-run", R._state("55555-666666666"))
        state_file = target / C.LEDGER_STATE_FILE
        before = state_file.read_bytes()
        link = self.root / C.AUTO_BUILD_LIVE_DIR / "linked-out"
        link.symlink_to(target, target_is_directory=True)
        for label, out_path in (("resolved", str(state_file)), ("through the link", str(link / C.LEDGER_STATE_FILE))):
            with self.subTest(label=label):
                out, err = io.StringIO(), io.StringIO()
                with mock.patch("session_analytics.cli.load_config", return_value=self.full), \
                     redirect_stdout(out), redirect_stderr(err):
                    code = main([
                        "export", "--db", self.dsn, "--format", C.EXPORT_FORMAT_HTML,
                        "--view", C.SNAPSHOT_RUNS, "--out", out_path,
                    ])
                self.assertEqual(code, C.EXIT_USAGE)
                self.assertIn("export input", err.getvalue())
                self.assertEqual(state_file.read_bytes(), before)

    def test_a_linked_ledger_file_cannot_bypass_opt_out_or_the_output_guard(self) -> None:
        import shutil

        target_root = Path(tempfile.mkdtemp(prefix="cct-linked-file-")).resolve()
        self.addCleanup(shutil.rmtree, target_root, True)
        state_target = target_root / "state.json"
        state_target.write_text(json.dumps(R._state("77777-888888888")), encoding="utf-8")
        events_target = target_root / "events.jsonl"
        events_target.write_text("", encoding="utf-8")
        ledger = self.root / C.AUTO_BUILD_LIVE_DIR / "linked-files"
        ledger.mkdir()
        (ledger / C.LEDGER_STATE_FILE).symlink_to(state_target)
        (ledger / C.LEDGER_EVENTS_FILE).symlink_to(events_target)
        with K.user_config(K.config_for(target_root, ingest_off=True)):
            cfg = replace(load_config(dsn=self.dsn), auto_build=self.cfg)
        with self.assertRaisesRegex(SnapshotError, "opted out"):
            snapshot.build(self.db, cfg, C.SNAPSHOT_RUNS, Options(), now=NOW)
        before = state_target.read_bytes()
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("session_analytics.cli.load_config", return_value=self.full), \
             redirect_stdout(out), redirect_stderr(err):
            code = main([
                "export", "--db", self.dsn, "--format", C.EXPORT_FORMAT_HTML,
                "--view", C.SNAPSHOT_RUNS, "--out", str(state_target),
            ])
        self.assertEqual(code, C.EXIT_USAGE)
        self.assertIn("export input", err.getvalue())
        self.assertEqual(state_target.read_bytes(), before)

    def test_out_must_not_overwrite_a_ledger_input(self) -> None:
        state_file = next(self.root.rglob("state.json"))
        before = state_file.read_bytes()
        out, err = io.StringIO(), io.StringIO()
        with mock.patch("session_analytics.cli.load_config", return_value=self.full), \
             redirect_stdout(out), redirect_stderr(err):
            code = main([
                "export", "--db", self.dsn, "--format", C.EXPORT_FORMAT_HTML,
                "--view", C.SNAPSHOT_RUNS, "--out", str(state_file),
            ])
        self.assertEqual(code, C.EXIT_USAGE)
        self.assertIn("export input", err.getvalue())
        self.assertEqual(state_file.read_bytes(), before)

    def test_it_refuses_when_the_ledgers_project_is_opted_out(self) -> None:
        with K.user_config(K.config_for(self.root, ingest_off=True)):
            cfg = replace(load_config(dsn=self.dsn), auto_build=self.cfg)
        with self.assertRaisesRegex(SnapshotError, "opted out"):
            snapshot.build(self.db, cfg, C.SNAPSHOT_RUNS, Options(), now=NOW)


class Benchmark(_Built):
    def test_the_figures_are_the_apis_and_leave_opted_out_sessions_out(self) -> None:
        db = Database.connect(self.sqlite_dsn())
        self.addCleanup(db.close)
        apply_ddl(db)
        for i, cost in ((1, 1.25), (2, 100.0625)):
            db.execute(
                "INSERT INTO copilot_session (id, copilot, session_id, project_path, duration_seconds, benchmark_run_dir) "
                "VALUES (?, ?, ?, ?, ?, ?)", (i, C.COPILOT_CLAUDE_CODE, f"s{i}", f"/work/p{i}", 60 * i, f"/runs/r{i}"))
            db.execute("INSERT INTO copilot_turn (session_id, sequence_num, role, cost_usd) VALUES (?, 1, 'assistant', ?)", (i, cost))
            db.execute(
                f"INSERT INTO {C.TBL_BENCHMARK_RESULT} (run_dir, benchmark_id, task_id, backend_id, run_id, attempt, "
                "result, session_ref, ingested_at) VALUES (?, 'b', 't', 'k', 'r', ?, 'pass', ?, '2026-12-20')", (f"/runs/r{i}", i, i))
        db.commit()
        with packaged_config():
            cfg = load_config()
        cfg = replace(cfg, noise=NO_NOISE)
        open_to_all = views.benchmark(db, cfg, OutboundPolicy(), Options(), NOW).data
        self.assertEqual(open_to_all, {**dashboard.benchmark_correlation(db, noise=cfg.noise), **dashboard.benchmark_outcomes(db)})
        self.assertEqual(open_to_all["by_result"][0]["total_cost_usd"], 101.3125)
        view = views.benchmark(db, cfg, OutboundPolicy(skip_ids=frozenset({2})), Options(), NOW)
        row = view.data["by_result"][0]
        self.assertEqual((view.data["sessions_total"], row["linked_sessions"], row["total_cost_usd"], row["avg_duration_seconds"]),
                         (1, 1, 1.25, 60.0))
        self.assertEqual((row["attempts"], view.left_out), (2, 1))


class Routing(_Built):
    def test_data_labels_collide_consistently_across_arms_and_values(self) -> None:
        from session_analytics import snapshot as sn
        from session_analytics.snapshot.views import DataKeys

        with packaged_config():
            cfg = replace(load_config(dsn="sqlite:///:memory:"), routing_evidence_roots=("/srv/evidence",))
        data = {
            "arms": DataKeys({
                "armB": {"tasks": DataKeys({"/srv/evidence/b": {"quality": 1}}),
                         "metrics": DataKeys({"/srv/evidence/m": 2})},
                "armA": {"tasks": DataKeys({"/srv/evidence/a": {"quality": 3}, "/srv/evidence/b": {"quality": 4}}),
                         "metrics": DataKeys({"/srv/evidence/m": 5})},
            }),
            "recs": [{"task_id": "/srv/evidence/b"}],
        }
        with sn._path_scope(cfg):
            patterns = sn._PATH_CONTEXT.get()
            lmap = sn._build_label_map(data, [], patterns)
            with sn._label_scope(lmap):
                cleaned = sn._clean(data, [])
        a, b, m = lmap["/srv/evidence/a"], lmap["/srv/evidence/b"], lmap["/srv/evidence/m"]
        self.assertEqual(len({a, b, m}), 3)
        self.assertEqual(set(cleaned["arms"]["armA"]["tasks"]), {a, b})
        self.assertEqual(set(cleaned["arms"]["armB"]["tasks"]), {b})
        self.assertEqual(cleaned["arms"]["armA"]["metrics"], {m: 5})
        self.assertEqual(cleaned["arms"]["armB"]["metrics"], {m: 2})
        self.assertEqual(cleaned["recs"][0]["task_id"], b)
        self.assertNotIn("/srv/evidence", repr(cleaned))

    def test_the_list_and_one_set_carry_the_served_figures(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="cct-snapshot-evidence-"))
        E.TestEvidenceLoading._publish_fixture(self, base)
        db = Database.connect(self.sqlite_dsn())
        self.addCleanup(db.close)
        apply_ddl(db)
        with packaged_config():
            cfg = replace(load_config(), routing_evidence_roots=(str(base / "out"),))
        entries = routing_evidence.load_evidence_sets(cfg.routing_evidence_roots)
        made, parsed = self.build(db, cfg, C.SNAPSHOT_ROUTING)
        data = parsed.document["data"]
        self.assertEqual(data["sets"], [dict(s) for s in routing_evidence.evidence_index(entries)["sets"]])
        served = routing_calibration.calibration_payload(entries, cfg)
        self.assertEqual([(g["id"], g["measured"], g["threshold"]) for g in data["calibration"]["report"]["gates"]],
                         [(g["id"], g["measured"], g["threshold"]) for g in served["report"]["gates"]])
        set_id = data["sets"][0]["set_id"]
        one, parsed = self.build(db, cfg, C.SNAPSHOT_ROUTING, id=set_id)
        report = parsed.document["data"]["report"]
        loaded = routing_evidence.find_evidence_set(entries, set_id)
        for arm, served_arm in loaded.report["arms"].items():
            self.assertEqual(report["arms"][arm]["quality"], served_arm["quality"])
            self.assertEqual(report["arms"][arm]["tasks"], served_arm["tasks"])
        self.assertTrue(parsed.document["data"]["recommendations"])
        self.assertNotIn("endpoint", one.html)
        self.assertNotIn(str(base), made.html + one.html)
        with self.assertRaisesRegex(SnapshotError, "no routing evidence set"):
            self.build(db, cfg, C.SNAPSHOT_ROUTING, id="nope")


class TheCommand(RegistryResetTestCase):
    def run_cli(self, *args: str) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with packaged_config(), redirect_stdout(out), redirect_stderr(err):
            code = main(["export", "--db", self.dsn, *args])
        return code, out.getvalue(), err.getvalue()

    def setUp(self) -> None:
        super().setUp()
        self.dsn = self.sqlite_dsn()
        self.out = Path(tempfile.mkdtemp(prefix="cct-snapshot-")) / "deep" / "report.html"
        # An empty store still exists before an export reads it: the export
        # opens it read-only and never initializes it.
        db = Database.connect(self.dsn)
        try:
            apply_ddl(db)
        finally:
            db.close()

    def test_a_missing_or_empty_store_is_never_created_or_initialized(self) -> None:
        base = Path(tempfile.mkdtemp(prefix="cct-snap-missing-"))
        self.dsn = f"sqlite:///{base / 'missing.db'}"
        code, out, err = self.run_cli("--format", "html", "--view", "sessions", "--id", "999")
        self.assertEqual((code, out), (C.EXIT_RUNTIME, ""), err)
        self.assertFalse((base / "missing.db").exists())
        empty = base / "empty.db"
        empty.write_bytes(b"")
        self.dsn = f"sqlite:///{empty}"
        code, out, err = self.run_cli("--format", "html", "--view", "sessions")
        self.assertEqual((code, out), (C.EXIT_RUNTIME, ""), err)
        self.assertEqual(empty.read_bytes(), b"")

    def test_an_old_schema_is_refused_without_applying_ddl(self) -> None:
        import sqlite3

        path = Path(tempfile.mkdtemp(prefix="cct-snap-old-")) / "old.db"
        conn = sqlite3.connect(path)
        conn.execute("CREATE TABLE copilot_session (id INTEGER PRIMARY KEY)")
        conn.commit()
        conn.close()
        before = path.read_bytes()
        self.dsn = f"sqlite:///{path}"
        code, out, err = self.run_cli("--format", "html", "--view", "sessions")
        self.assertEqual((code, out), (C.EXIT_RUNTIME, ""), err)
        self.assertIn("schema version", err)
        self.assertEqual(path.read_bytes(), before)

    def test_out_must_not_resolve_to_the_source_database(self) -> None:
        import os

        from session_analytics.relational.db import sqlite_target

        source = Path(sqlite_target(self.dsn))
        before = source.read_bytes()
        for label, out_path in (
            ("absolute", str(source)),
            ("relative", os.path.relpath(source)),
        ):
            with self.subTest(label=label):
                code, out, err = self.run_cli(
                    "--format", "html", "--view", "benchmark", "--out", out_path)
                self.assertEqual((code, out), (C.EXIT_USAGE, ""))
                self.assertIn("source database", err)
                self.assertEqual(source.read_bytes(), before)
        link = source.parent / "link.html"
        link.symlink_to(source)
        hard = source.parent / "hard.html"
        os.link(source, hard)
        for label, out_path in (("symlink", str(link)), ("hard link", str(hard))):
            with self.subTest(label=label):
                code, out, err = self.run_cli(
                    "--format", "html", "--view", "benchmark", "--out", out_path)
                self.assertEqual((code, out), (C.EXIT_USAGE, ""))
                self.assertIn("source database", err)
                self.assertEqual(source.read_bytes(), before)

    def test_out_must_not_overwrite_the_source_sidecar_files(self) -> None:
        import sqlite3

        from session_analytics.relational.db import sqlite_target

        source = Path(sqlite_target(self.dsn))
        conn = sqlite3.connect(source)
        self.addCleanup(conn.close)
        conn.execute("PRAGMA journal_mode=WAL")
        conn.execute("PRAGMA wal_autocheckpoint=0")
        conn.execute("CREATE TABLE IF NOT EXISTS sidecar_probe (x)")
        conn.execute("INSERT INTO sidecar_probe VALUES (1)")
        conn.commit()
        sidecars = [Path(str(source) + suffix) for suffix in ("-wal", "-shm", "-journal")]
        self.assertTrue(sidecars[0].exists(), "the open writer keeps a WAL file")
        before = {p: (p.read_bytes() if p.exists() else None) for p in sidecars}
        for sidecar in sidecars:
            with self.subTest(sidecar=sidecar.name):
                code, out, err = self.run_cli(
                    "--format", "html", "--view", "benchmark", "--out", str(sidecar))
                self.assertEqual((code, out), (C.EXIT_USAGE, ""))
                self.assertIn("source database", err)
                for p in sidecars:
                    self.assertEqual(p.read_bytes() if p.exists() else None, before[p])

    def test_out_guard_uses_the_database_sqlite_actually_opens(self) -> None:
        # link -> base/real/sub: link/../store.db is base/real/store.db to
        # SQLite (symlink first, then ".."), though a lexical abspath says
        # base/store.db. The physical database is the one that must be refused.
        import os
        import sqlite3

        base = Path(tempfile.mkdtemp(prefix="cct-snap-link-"))
        (base / "real" / "sub").mkdir(parents=True)
        (base / "link").symlink_to(base / "real" / "sub")
        physical = base / "real" / "store.db"
        lexical = base / "store.db"
        for path in (physical, lexical):
            conn = sqlite3.connect(path)
            conn.execute("CREATE TABLE IF NOT EXISTS t(x)")
            conn.commit()
            conn.close()
        db = Database.connect(f"sqlite:///{physical}")
        try:
            apply_ddl(db)
        finally:
            db.close()
        before = physical.read_bytes()
        self.dsn = f"sqlite:///{base}/link/../store.db"
        code, out, err = self.run_cli(
            "--format", "html", "--view", "benchmark", "--out", str(physical))
        self.assertEqual((code, out), (C.EXIT_USAGE, ""))
        self.assertIn("source database", err)
        self.assertEqual(physical.read_bytes(), before)

    def test_options_that_do_not_go_together_are_refused(self) -> None:
        html = ("--format", "html")
        for args in (
            html, ("--view", "sessions"), ("--id", "1"), ("--limit", "5"), ("--with-text",),
            (*html, "--view", "sessions", "--table", "turns"), (*html, "--view", "sessions", "--raw"),
            (*html, "--view", "benchmark", "--id", "1"), (*html, "--view", "runs", "--limit", "5"),
            (*html, "--view", "sessions", "--with-text"), (*html, "--view", "runs", "--id", "x", "--with-text"),
        ):
            with self.subTest(args=args):
                code, out, err = self.run_cli(*args, "--out", str(self.out))
                self.assertEqual((code, out), (C.EXIT_USAGE, ""))
                self.assertTrue(err.startswith("error: "), err)
                self.assertFalse(self.out.exists())

    def test_it_writes_one_private_file_and_says_what_was_left_out(self) -> None:
        code, out, err = self.run_cli("--format", "html", "--view", "benchmark", "--out", str(self.out))
        self.assertEqual((code, out), (C.EXIT_OK, ""), err)
        self.assertEqual(err, "export: benchmark snapshot: 0 sessions left out (project opted out); session text left out\n")
        self.assertEqual(stat.S_IMODE(self.out.stat().st_mode), 0o600)
        self.assertEqual([p.name for p in self.out.parent.iterdir()], ["report.html"])
        assert_inert(self, self.out.read_text(encoding="utf-8"))
        code, out, _ = self.run_cli("--format", "html", "--view", "benchmark")
        self.assertEqual((code, out[:15]), (C.EXIT_OK, "<!DOCTYPE html>"))

    def test_every_view_of_an_empty_store_is_a_page(self) -> None:
        empty = tempfile.mkdtemp(prefix="cct-no-ledgers-")
        for view in C.SNAPSHOT_VIEWS:
            with self.subTest(view=view), mock.patch.object(auto_build, "resolve_root", lambda cfg: Path(empty) / "none"):
                code, out, err = self.run_cli("--format", "html", "--view", view)
                self.assertEqual(code, C.EXIT_OK, err)
                assert_inert(self, out)

    def test_a_failure_leaves_the_file_that_was_there(self) -> None:
        self.out.parent.mkdir()
        self.out.write_text("before", encoding="utf-8")
        args = ("--format", "html", "--view", "sessions", "--out", str(self.out))
        self.assertEqual(self.run_cli(*args, "--id", "999")[0], C.EXIT_RUNTIME)
        self.assertEqual(self.run_cli(*args, "--id", "abc")[0], C.EXIT_RUNTIME)
        with mock.patch("os.replace", side_effect=OSError("disk full")):
            self.assertEqual(self.run_cli(*args)[0], C.EXIT_RUNTIME)
        self.assertEqual(self.out.read_text(encoding="utf-8"), "before")
        self.assertEqual([p.name for p in self.out.parent.iterdir()], ["report.html"])


if __name__ == "__main__":
    unittest.main()
