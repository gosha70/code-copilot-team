"""The CCT home resolver (#411): one rule, the same in bash, Python and TypeScript."""
from __future__ import annotations

import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import session_analytics.tests  # noqa: F401 - the suite's own home
from session_analytics import home as H


class TheHomeResolver(unittest.TestCase):
    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="cct-home-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, True))
        self.env = mock.patch.dict(os.environ, {"HOME": str(self.tmp), "USERPROFILE": str(self.tmp)}, clear=False)
        self.env.start()
        os.environ.pop(H.ENV_HOME, None)
        self.addCleanup(self.env.stop)

    def test_the_default_home_is_dot_cct(self) -> None:
        self.assertEqual(H.cct_home(), self.tmp / ".cct")
        self.assertEqual(H.cct_home_path("providers.toml"), self.tmp / ".cct" / "providers.toml")

    def test_an_entry_only_in_the_old_home_is_unmigrated(self) -> None:
        old = self.tmp / ".code-copilot-team" / "providers.toml"
        old.parent.mkdir()
        old.write_text("x")
        path = H.cct_home_path("providers.toml")
        self.assertEqual(path, self.tmp / ".cct" / "providers.toml")  # never the old one
        self.assertEqual(H.unmigrated(path), old)
        self.assertEqual(
            H.unmigrated_note(path),
            f"providers.toml is still in the old home, at {old}, which CCT no longer reads. "
            f"Move it with: cct home migrate")
        # ...and an entry the old home lacks is not.
        self.assertIsNone(H.unmigrated(H.cct_home_path("routing.toml")))
        self.assertIsNone(H.unmigrated_note(H.cct_home_path("routing.toml")))
        # ...nor is a path outside the home (an override).
        self.assertIsNone(H.unmigrated(self.tmp / "elsewhere" / "providers.toml"))

    def test_a_nested_path_is_unmigrated_with_its_top_level_entry(self) -> None:
        # An old pi/ and no pi/audit.log anywhere: nothing may create
        # ~/.cct/pi, which would shadow it.
        (self.tmp / ".code-copilot-team" / "pi").mkdir(parents=True)
        log = H.cct_home_path("pi/audit.log")
        self.assertEqual(H.unmigrated(log), self.tmp / ".code-copilot-team" / "pi")
        (self.tmp / ".cct" / "pi").mkdir(parents=True)
        self.assertIsNone(H.unmigrated(log))

    def test_a_dangling_home_entry_still_selects_the_home(self) -> None:
        # A broken ~/.cct/providers.toml must not silently revive the stale
        # legacy copy: the home is selected and fails loudly there.
        (self.tmp / ".cct").mkdir()
        (self.tmp / ".code-copilot-team").mkdir()
        (self.tmp / ".code-copilot-team" / "providers.toml").write_text("stale")
        try:
            (self.tmp / ".cct" / "providers.toml").symlink_to(self.tmp / "nowhere")
        except OSError:
            if os.name != "nt":
                raise
            self.skipTest("symlinks unavailable")
        self.assertIsNone(H.unmigrated(H.cct_home_path("providers.toml")))
        self.assertEqual(H.legacy_hits(), [])

    def test_the_home_wins_when_both_have_the_entry(self) -> None:
        for d in (".cct", ".code-copilot-team"):
            (self.tmp / d).mkdir()
            (self.tmp / d / "session-analytics.json").write_text("{}")
        self.assertIsNone(H.unmigrated(H.cct_home_path("session-analytics.json")))

    def test_cct_home_overrides_everything_with_no_fallback(self) -> None:
        (self.tmp / ".code-copilot-team").mkdir()
        (self.tmp / ".code-copilot-team" / "providers.toml").write_text("x")
        with mock.patch.dict(os.environ, {H.ENV_HOME: "/srv/cct"}):
            self.assertEqual(H.cct_home(), Path("/srv/cct"))
            self.assertEqual(H.cct_home_path("providers.toml"), Path("/srv/cct/providers.toml"))
            self.assertIsNone(H.unmigrated(H.cct_home_path("providers.toml")))
            self.assertEqual(H.legacy_hits(), [])

    def test_legacy_hits_lists_what_is_only_in_the_legacy_home(self) -> None:
        self.assertEqual(H.legacy_hits(), [])
        (self.tmp / ".code-copilot-team" / "pi").mkdir(parents=True)
        (self.tmp / ".code-copilot-team" / "providers.toml").write_text("x")
        (self.tmp / ".cct").mkdir()
        (self.tmp / ".cct" / "providers.toml").write_text("y")
        self.assertEqual(H.legacy_hits(), ["pi"])


class ConfigUsesTheResolver(unittest.TestCase):
    """config.py's three home-relative defaults follow the one rule."""

    def setUp(self) -> None:
        self.tmp = Path(tempfile.mkdtemp(prefix="cct-home-cfg-"))
        self.addCleanup(lambda: __import__("shutil").rmtree(self.tmp, True))
        self.env = mock.patch.dict(os.environ, {"HOME": str(self.tmp), "USERPROFILE": str(self.tmp)}, clear=False)
        self.env.start()
        for k in (H.ENV_HOME, "CCT_HARNESS_STAMPS", "CCT_SA_KUZU_PATH", "CCT_SA_DB", "CCT_SA_DSN"):
            os.environ.pop(k, None)
        self.addCleanup(self.env.stop)
        from session_analytics import config
        # The .env of these tests is in their own temp home.
        parse = config.parse_env_file
        dotenv = mock.patch.object(config, "parse_env_file", lambda path=self.tmp / "dotenv": parse(path))
        dotenv.start()
        self.addCleanup(dotenv.stop)

    def old(self, name: str, text: str = "") -> Path:
        path = self.tmp / ".code-copilot-team" / name
        path.parent.mkdir(exist_ok=True)
        path.write_text(text)
        return path

    def migrate(self) -> None:
        (self.tmp / ".code-copilot-team").rename(self.tmp / ".cct")

    def test_defaults_point_at_the_home(self) -> None:
        from session_analytics.config import load_config
        cfg = load_config(dsn="sqlite:///:memory:")
        self.assertEqual(cfg.harness_stamps_path, (self.tmp / ".cct" / "harness-stamps.jsonl").as_posix())
        self.assertTrue(cfg.kuzu_path.startswith(str(self.tmp / ".cct")))

    def test_an_unmigrated_entry_stops_the_load_until_it_is_moved(self) -> None:
        # #594: defaults standing in for the user's config would ingest the
        # projects it opts out; a new store or graph would shadow the old one.
        from session_analytics.config import ConfigError, load_config
        store = f"sqlite:///{self.tmp / '.cct' / 'session-analytics.db'}"
        for name, dsn in (("session-analytics.json", "sqlite:///:memory:"),
                          ("harness-stamps.jsonl", "sqlite:///:memory:"),
                          ("session-analytics-graph", "sqlite:///:memory:"),
                          ("session-analytics.db", store)):
            with self.subTest(name):
                old = self.old(name, "{}")
                with self.assertRaisesRegex(ConfigError, f"{name} is still in the old home.*cct home migrate"):
                    load_config(dsn=dsn)
                self.assertFalse((self.tmp / ".cct").exists())
                self.assertEqual(old.read_text(), "{}")
                old.unlink()

    def test_an_opted_out_project_is_not_ingested_by_default(self) -> None:
        # Through the real command: it stops before a session is read, and
        # after the move the opt-out applies.
        import contextlib
        import io

        from session_analytics import cli
        from session_analytics.config import load_config
        self.old("session-analytics.json", '{"projects": {"/secret/repo": {"ingest": "off"}}}')
        db = self.tmp / "store.db"
        err = io.StringIO()
        with contextlib.redirect_stderr(err), contextlib.redirect_stdout(io.StringIO()):
            rc = cli.main(["ingest", "--db", f"sqlite:///{db}"])
        self.assertNotEqual(rc, 0)
        self.assertIn("cct home migrate", err.getvalue())
        self.assertFalse(db.exists())
        self.migrate()
        self.assertIn("/secret/repo", load_config(dsn="sqlite:///:memory:").projects)

    def test_setup_names_no_store_that_would_shadow_the_old_one(self) -> None:
        from session_analytics import setup_cmd
        from session_analytics.config import ConfigError
        self.old("session-analytics.db", "store")
        env_file = self.tmp / "written.env"
        default = f"sqlite:///{self.tmp / '.cct' / 'session-analytics.db'}"
        with mock.patch.object(setup_cmd, "DEFAULT_DSN", default):  # computed at import, from another HOME
            with self.assertRaisesRegex(ConfigError, "cct home migrate"):
                setup_cmd.run_setup(interactive=False, env_path=env_file)
            self.assertFalse(env_file.exists())
            self.migrate()
            setup_cmd.run_setup(interactive=False, env_path=env_file)
        self.assertIn(default, env_file.read_text())

    def test_the_first_run_does_not_fall_back_to_a_store_that_would_shadow(self) -> None:
        # A .env with no database: quickstart uses the default store.
        from session_analytics import config, quickstart, setup_cmd
        self.old("session-analytics.db", "store")
        default = f"sqlite:///{self.tmp / '.cct' / 'session-analytics.db'}"
        with mock.patch.object(setup_cmd, "DEFAULT_DSN", default), \
                mock.patch.object(config, "is_initialized", lambda: True):
            with self.assertRaisesRegex(config.ConfigError, "cct home migrate"):
                quickstart.ensure_config()
            self.migrate()
            self.assertEqual(quickstart.ensure_config(), default)

    def test_a_configured_store_in_the_old_home_is_refused_with_its_new_path(self) -> None:
        # Setup before 2.1 wrote the old path into .env. After a migrate it
        # names a store that is gone; opening it would create it again, empty.
        from session_analytics.config import ConfigError, load_config
        old = self.old("session-analytics.db", "store")
        dsn = f"sqlite:///{old}"
        moved = self.tmp / ".cct" / "session-analytics.db"
        (self.tmp / "dotenv").write_text(f"CCT_SA_DB={dsn}\n")
        for when in ("before the move", "after it"):
            with self.subTest(when):
                with self.assertRaisesRegex(ConfigError, f"is in the old home.*cct home migrate, then use its new path, {moved} .CCT_SA_DB in .env"):
                    load_config()
                with self.assertRaisesRegex(ConfigError, "is in the old home"):
                    load_config(dsn=dsn)  # --db
                self.assertFalse(moved.exists() if when == "before the move" else old.exists())
            if when == "before the move":
                self.migrate()
        (self.tmp / "dotenv").write_text(f"CCT_SA_DB=sqlite:///{moved}\n")
        self.assertEqual(load_config().dsn, f"sqlite:///{moved}")

    def test_a_graph_configured_in_the_old_home_is_refused(self) -> None:
        from session_analytics.config import ConfigError, load_config
        (self.tmp / "dotenv").write_text(f"CCT_SA_KUZU_PATH={self.tmp}/.code-copilot-team/graph\n")
        with self.assertRaisesRegex(ConfigError, "graph is in the old home.*CCT_SA_KUZU_PATH in .env"):
            load_config(dsn="sqlite:///:memory:")

    def test_a_relative_sqlite_dsn_in_the_old_home_is_refused(self) -> None:
        # sqlite3 opens a relative path against the working directory; the
        # guard must validate the path it opens, not the relative text.
        from session_analytics.config import ConfigError, load_config
        old_dir = self.tmp / ".code-copilot-team"
        old_dir.mkdir()
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(old_dir)
        with self.assertRaisesRegex(ConfigError, "is in the old home.*cct home migrate"):
            load_config(dsn="sqlite:///session-analytics.db")
        self.assertFalse((old_dir / "session-analytics.db").exists())

    def test_a_relative_sqlite_dsn_into_the_old_home_is_refused(self) -> None:
        from session_analytics.config import ConfigError, load_config
        (self.tmp / ".code-copilot-team").mkdir()
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(self.tmp)
        with self.assertRaisesRegex(ConfigError, "is in the old home.*cct home migrate"):
            load_config(dsn="sqlite:///.code-copilot-team/store.db")
        self.assertFalse((self.tmp / ".code-copilot-team" / "store.db").exists())

    def test_a_sqlite_dsn_with_symlink_dotdot_is_resolved_physically_to_the_old_home(self) -> None:
        # SQLite resolves symlinks before "..": link -> legacy/sub makes
        # link/../store.db land inside the old home, though a lexical
        # abspath would name a path outside it.
        from session_analytics.config import ConfigError, load_config
        legacy = self.tmp / ".code-copilot-team"
        (legacy / "sub").mkdir(parents=True)
        (self.tmp / "link").symlink_to(legacy / "sub")
        cwd = os.getcwd()
        self.addCleanup(os.chdir, cwd)
        os.chdir(self.tmp)
        for dsn in (f"sqlite:///{self.tmp}/link/../store.db", "sqlite:///link/../store.db"):
            with self.subTest(dsn=dsn):
                with self.assertRaisesRegex(ConfigError, "is in the old home.*cct home migrate"):
                    load_config(dsn=dsn)
                self.assertFalse((legacy / "store.db").exists())

    def test_a_legacy_symlink_to_the_active_home_is_not_an_old_home(self) -> None:
        from session_analytics.config import load_config
        (self.tmp / ".cct").mkdir()
        (self.tmp / ".code-copilot-team").symlink_to(self.tmp / ".cct")
        cfg = load_config(dsn="sqlite:///:memory:")
        self.assertTrue(cfg.kuzu_path.startswith(str(self.tmp / ".cct")))

    def test_a_graph_directory_in_the_home_does_not_shadow_an_unmigrated_graph(self) -> None:
        # CCT_SA_KUZU_PATH=~/.cct means ~/.cct/session-analytics-graph: the
        # guard checks the expanded store file, not the directory.
        from session_analytics.config import ConfigError, load_config
        self.old("session-analytics-graph", "graph")
        (self.tmp / ".cct").mkdir()
        (self.tmp / "dotenv").write_text("CCT_SA_KUZU_PATH=~/.cct\n")
        with self.assertRaisesRegex(ConfigError, "session-analytics-graph is still in the old home.*cct home migrate"):
            load_config(dsn="sqlite:///:memory:")

    def test_cct_home_set_skips_the_old_home(self) -> None:
        from session_analytics.config import load_config
        self.old("session-analytics.json", '{"redaction_mode": "none"}')
        with mock.patch.dict(os.environ, {H.ENV_HOME: str(self.tmp / "mine")}):
            self.assertNotEqual(load_config(dsn="sqlite:///:memory:").redaction_mode, "none")
            dsn = f"sqlite:///{self.old('session-analytics.db')}"
            self.assertEqual(load_config(dsn=dsn).dsn, dsn)  # a path there is like any other

    def test_studio_names_an_unmigrated_registry(self) -> None:
        from session_analytics.routing_registry import registry_summary
        with mock.patch.dict(os.environ):
            os.environ.pop("CCT_ROUTING_REGISTRY", None)
            self.assertEqual(registry_summary()["configured"], False)
            self.old("routing.toml")
            self.assertIn("cct home migrate", registry_summary()["error"])


if __name__ == "__main__":
    unittest.main()
