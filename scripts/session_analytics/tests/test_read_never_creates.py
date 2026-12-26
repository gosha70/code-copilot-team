"""Looking at a page never makes a store and never changes its schema.

A store is created, and its schema applied, by a start or by a write. Each test
here compares what is on disk before and after a read: T1 to T9 hold the reads,
G1 to G8 hold what must keep working beside them
(specs/session-analytics-read-only-opens/spec.md, FR-10).

Every store is made in a temporary directory of the test's own.
"""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import importlib.util
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from typing import Any, Iterator, Optional
from unittest import mock

# First: the package computes some default paths when it is imported.
import session_analytics.tests  # noqa: F401

from session_analytics import config as cfgmod
from session_analytics import constants as C
from session_analytics import pipeline_jobs as pj
from session_analytics._register import register_all
from session_analytics.ingest.pipeline import ingest
from session_analytics.relational import db as dbmod
from session_analytics.relational.db import Database
from session_analytics.tests.support import CLAUDE_CODE_ROOT, RegistryResetTestCase


def _installed(*names: str) -> bool:
    return all(importlib.util.find_spec(name) is not None for name in names)


_FASTAPI = _installed("fastapi", "httpx")
_KUZU = _installed("kuzu")
_MCP = _installed("mcp")

#: Schema 16 added these two tables and nothing else, so a store without them
#: that says 15 is a schema 15 store.
CLAIM_TABLES = (C.TBL_HEURISTIC_CLAIM_LABEL, C.TBL_HUMAN_CLAIM_LABEL)
OLD_VERSION = 15

CONFIG = "/api/config"
STATUS = "/api/pipeline/status"
LISTING = "/api/pipeline/sessions"
KPIS = "/api/dashboard/kpis"
READS = (CONFIG, STATUS, LISTING, KPIS, "/api/sessions", "/api/runs")
#: How each read is asked for: the list names the one copilot the fixture is for.
PARAMS = {LISTING: {"copilot": C.COPILOT_CLAUDE_CODE}}

#: #103: a host the API admits; TestClient's own default is refused.
BASE_URL = "http://127.0.0.1:8765"

JOB_TIMEOUT_SECONDS = 60
WRITER_TIMEOUT_SECONDS = 60
POLL_SECONDS = 0.02
#: How long the waiting writer keeps its transaction open: well inside the five
#: seconds a SQLite connection waits for a lock by default.
HOLD_SECONDS = 2
SPILLED_BYTES = 1_000_000
DIED = 137

#: A process of its own that writes the store named by argv[1] in journal mode
#: argv[2]: it makes the file argv[3] once its transaction has spilled out of the
#: page cache, then waits and commits, or ends there without committing.
WRITER = f"""
import os, sqlite3, sys, time
from pathlib import Path

store, journal_mode, marker, end = sys.argv[1:]
conn = sqlite3.connect(store, isolation_level=None)
conn.execute("PRAGMA journal_mode = " + journal_mode)
conn.execute("PRAGMA cache_size = 10")
conn.execute("CREATE TABLE filler (body BLOB)")
conn.execute("BEGIN IMMEDIATE")
for _ in range(1000):
    conn.execute("INSERT INTO filler (body) VALUES (zeroblob(10000))")
Path(marker).touch()
if end == "die":
    os._exit({DIED})
time.sleep({HOLD_SECONDS})
conn.execute("COMMIT")
conn.close()
"""


def dsn_for(store: Path) -> str:
    return f"sqlite:///{store}"


def on_disk(directory: Path) -> dict[str, tuple[int, int, str]]:
    """Everything under ``directory``: path -> size, modification time, hash."""
    found = {}
    for path in sorted(directory.rglob("*")):
        stat = path.stat()
        body = hashlib.sha256(path.read_bytes()).hexdigest() if path.is_file() else "directory"
        found[str(path.relative_to(directory))] = (stat.st_size, stat.st_mtime_ns, body)
    return found


def tables_and_version(store: Path) -> tuple[set[str], int]:
    with contextlib.closing(Database.connect(dsn_for(store), sqlite_mode=dbmod.SQLITE_MODE_RO)) as db:
        tables = {name for (name,) in db.query("SELECT name FROM sqlite_master WHERE type = 'table'")}
        return tables, db.query_one("SELECT MAX(version) FROM schema_version")[0]


class _StoreCase(RegistryResetTestCase):
    """One temporary directory for the store and nothing else, so that anything
    a read makes there is seen, and one beside it for what the test needs."""

    def setUp(self) -> None:
        super().setUp()
        tmp = tempfile.TemporaryDirectory(prefix="cct-sa-read-")
        self.addCleanup(tmp.cleanup)
        self.dir = Path(tmp.name) / "store"
        self.scratch = Path(tmp.name) / "scratch"
        self.dir.mkdir()
        self.scratch.mkdir()
        self.store = self.dir / "sa.db"
        self.dsn = dsn_for(self.store)
        # Under a directory that does not exist, which a creating open makes.
        self.graph = self.dir / "graph" / "graph.kuzu"
        patcher = mock.patch.dict("os.environ", {
            # The fixture session is five seconds long, which the noise rule
            # (#307) would leave out of every count.
            cfgmod.ENV_NOISE_MIN_DURATION: "0",
            cfgmod.ENV_SOURCE_PREFIX + "CLAUDE_CODE": str(CLAUDE_CODE_ROOT),
            cfgmod.ENV_AUTO_BUILD_ROOT: str(self.scratch),
        })
        patcher.start()
        self.addCleanup(patcher.stop)
        register_all()

    # ── the stores ─────────────────────────────────────────────────────
    def clear(self) -> None:
        for path in sorted(self.dir.rglob("*"), reverse=True):
            path.rmdir() if path.is_dir() else path.unlink()

    def put_loaded(self) -> None:
        """A store at the current schema that holds the fixture session."""
        ingest(dsn=self.dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT, full=True)

    def put_empty(self) -> None:
        self.store.touch()

    def put_old(self) -> None:
        """A schema 15 store that holds the fixture session."""
        self.put_loaded()
        with contextlib.closing(Database.connect(self.dsn)) as db:
            for table in CLAIM_TABLES:
                db.execute(f"DROP TABLE {table}")
            db.execute("DELETE FROM schema_version")
            db.execute("INSERT INTO schema_version (version, applied_at) VALUES (?, 'x')", (OLD_VERSION,))
            db.commit()

    def status(self) -> dict[str, Any]:
        return pj.status(self.dsn, str(self.graph))


class TestStatus(_StoreCase):
    def test_t1_an_absent_store_is_not_created(self) -> None:
        body = self.status()
        self.assertEqual(on_disk(self.dir), {})
        self.assertFalse(body["store_reachable"])
        self.assertEqual(set(body["counts"].values()), {0})

    def test_t2_an_empty_file_stays_as_it_was(self) -> None:
        self.put_empty()
        before = on_disk(self.dir)
        body = self.status()
        self.assertEqual(on_disk(self.dir), before)
        self.assertFalse(body["store_reachable"])
        self.assertEqual(set(body["counts"].values()), {0})

    def test_t3_an_older_store_is_read_and_not_changed(self) -> None:
        self.put_old()
        before = on_disk(self.dir)
        body = self.status()
        self.assertEqual(on_disk(self.dir), before)
        self.assertEqual(tables_and_version(self.store)[1], OLD_VERSION)
        self.assertTrue(body["store_reachable"])
        self.assertEqual(body["counts"]["sessions"], 1)

    def test_t4_a_postgres_store_is_sent_only_selects(self) -> None:
        dsns: list[str] = []
        statements: list[str] = []

        class Cursor:
            def execute(self, sql: str, params: Any = ()) -> None:
                statements.append(" ".join(sql.split()))

            def fetchone(self) -> tuple:
                return (0,)

            def fetchall(self) -> list:
                return []

        class Connection:
            def cursor(self) -> Cursor:
                return Cursor()

            def commit(self) -> None:
                pass

            def close(self) -> None:
                pass

        def connect(dsn: str) -> Connection:
            dsns.append(dsn)
            return Connection()

        stand_in = types.ModuleType("psycopg")
        stand_in.connect = connect  # type: ignore[attr-defined]
        stand_in.Error = type("Error", (Exception,), {})  # type: ignore[attr-defined]
        # Not mock.patch.dict: it would also drop every module that is first
        # imported while the stand-in is in place.
        installed = sys.modules.get("psycopg")
        sys.modules["psycopg"] = stand_in
        try:
            dsn = "postgresql://someone@db.invalid:5432/sessions"
            body = pj.status(dsn, str(self.graph))
        finally:
            if installed is None:
                del sys.modules["psycopg"]
            else:
                sys.modules["psycopg"] = installed
        self.assertEqual(dsns, [dsn])
        self.assertTrue(statements)
        self.assertEqual([s for s in statements if not s.startswith("SELECT ")], [])
        self.assertTrue(body["store_reachable"])


@unittest.skipUnless(_FASTAPI, "fastapi/httpx not installed; API tests skipped (covered in CI)")
class _ApiCase(_StoreCase):
    def start(self) -> None:
        """What ``serve`` and ``start`` do: create the app over the store."""
        from fastapi.testclient import TestClient

        from session_analytics.api.server import create_app

        # A person sees a 500 where a test would see the exception.
        self.client = TestClient(
            create_app(self.dsn, str(self.graph)), base_url=BASE_URL, raise_server_exceptions=False)

    def get(self, path: str) -> Any:
        return self.client.get(path, params=PARAMS.get(path))

    def reachable(self, path: str) -> bool:
        body = self.get(path).json()
        return (body["readiness"] if path == CONFIG else body)["store_reachable"]

    def run_step(self, step: str, body: Optional[dict] = None) -> dict[str, Any]:
        """Press a step's button and wait for its job to end."""
        answer = self.client.post(f"/api/pipeline/run/{step}", json=body or {})
        self.assertEqual(answer.status_code, 200, answer.text)
        deadline = time.monotonic() + JOB_TIMEOUT_SECONDS
        while (job := pj.job_state(step))["state"] == "running":
            self.assertLess(time.monotonic(), deadline, f"{step} did not end")
            time.sleep(POLL_SECONDS)
        return job


class TestApiReads(_ApiCase):
    def test_t5_no_read_brings_back_a_store_that_was_removed(self) -> None:
        self.start()
        for path in READS:
            with self.subTest(read=path):
                self.clear()
                answer = self.get(path)
                self.assertEqual(on_disk(self.dir), {})
                if path in (CONFIG, STATUS):
                    self.assertEqual(answer.status_code, 200)
                    self.assertFalse(self.reachable(path))

    def test_t6_no_read_changes_a_store_put_in_place_later(self) -> None:
        self.start()
        for put, readable in ((self.put_empty, False), (self.put_old, True), (self.put_loaded, True)):
            for path in READS:
                with self.subTest(store=put.__name__, read=path):
                    self.clear()
                    put()
                    before = on_disk(self.dir)
                    self.get(path)
                    self.assertEqual(on_disk(self.dir), before)
                    if path in (CONFIG, STATUS):
                        self.assertEqual(self.reachable(path), readable)

    @unittest.skipUnless(_KUZU, "kuzu not installed; the similar step needs it")
    def test_t7_the_similar_step_does_not_make_the_graph_it_needs(self) -> None:
        self.start()
        job = self.run_step(pj.STEP_SIMILAR)
        self.assertEqual(job["state"], "failed", job)
        self.assertIn("the graph is not built yet — run Build knowledge graph first", job["message"])
        self.assertEqual(list(on_disk(self.dir)), [self.store.name])

    def test_t9_a_person_loads_again_after_the_store_went_missing(self) -> None:
        for put in (None, self.put_empty):
            with self.subTest(store="removed" if put is None else "an empty file"):
                self.clear()
                self.start()
                self.clear()
                if put is not None:
                    put()
                before = on_disk(self.dir)

                listing = self.get(LISTING)
                self.assertEqual(listing.status_code, 200, listing.text)
                body = listing.json()
                self.assertEqual((body["total"], body["new"]), (1, 1))
                self.assertFalse(body["sessions"][0]["loaded"])
                self.assertIsNone(body["sessions"][0]["store_id"])
                self.assertFalse(self.reachable(STATUS))
                self.assertEqual(on_disk(self.dir), before)

                job = self.run_step(pj.STEP_INGEST, {"load": {"copilots": [C.COPILOT_CLAUDE_CODE]}})
                self.assertEqual(job["state"], "done", job)
                kpis = self.get(KPIS)
                self.assertEqual(kpis.status_code, 200, kpis.text)
                self.assertEqual(kpis.json()["totals"]["sessions"], 1)
                body = self.get(LISTING).json()
                self.assertEqual(body["new"], 0)
                self.assertTrue(body["sessions"][0]["loaded"])
                self.assertIsInstance(body["sessions"][0]["store_id"], int)


@unittest.skipUnless(_MCP, "mcp SDK not installed")
class TestMcpReads(_StoreCase):
    def test_t8_a_tool_does_not_create_the_store(self) -> None:
        from mcp.server.fastmcp.exceptions import ToolError

        from session_analytics.mcp.server import build_server

        server = build_server(self.dsn, str(self.graph))
        with self.assertRaises(ToolError):
            asyncio.run(server.call_tool("search_sessions", {}))
        self.assertEqual(on_disk(self.dir), {})


class TestWhatStays(_ApiCase):
    def test_g1_starting_the_api_creates_the_store(self) -> None:
        self.start()
        tables, version = tables_and_version(self.store)
        self.assertEqual(version, dbmod._SCHEMA_VERSION)
        self.assertLessEqual(set(CLAIM_TABLES), tables)
        kpis = self.get(KPIS)
        self.assertEqual(kpis.status_code, 200, kpis.text)
        self.assertEqual(kpis.json()["totals"]["sessions"], 0)
        self.assertTrue(self.reachable(CONFIG))
        self.assertTrue(self.reachable(STATUS))

    def test_g2_starting_the_api_brings_an_older_store_up_in_place(self) -> None:
        self.put_old()
        tables, version = tables_and_version(self.store)
        self.assertEqual(version, OLD_VERSION)
        self.assertFalse(set(CLAIM_TABLES) & tables)
        self.start()
        tables, version = tables_and_version(self.store)
        self.assertEqual(version, dbmod._SCHEMA_VERSION)
        self.assertLessEqual(set(CLAIM_TABLES), tables)
        self.assertEqual(self.get(KPIS).json()["totals"]["sessions"], 1)

    def test_g3_a_file_that_is_no_database_is_refused_and_kept(self) -> None:
        self.start()
        self.clear()
        self.store.write_bytes(b"this is not a database\n" * 100)
        before = on_disk(self.dir)
        self.assertEqual(self.get(LISTING).status_code, 503)
        self.assertEqual(on_disk(self.dir), before)

    def test_g6_a_start_that_did_not_reach_the_store_is_finished_later(self) -> None:
        # Here the store's directory is missing at the start; for a person it
        # is a PostgreSQL server that comes up after the API.
        for path in (CONFIG, STATUS, LISTING):
            with self.subTest(read=path):
                self.clear()
                self.dir.rmdir()
                self.start()
                self.assertFalse(self.reachable(STATUS))
                self.assertFalse(self.dir.exists())

                self.dir.mkdir()
                self.assertEqual(self.get(KPIS).status_code, 500)
                self.assertEqual(on_disk(self.dir), {})
                answer = self.get(path)
                self.assertEqual(answer.status_code, 200, answer.text)
                self.assertEqual(tables_and_version(self.store)[1], dbmod._SCHEMA_VERSION)
                self.assertTrue(self.reachable(STATUS))
                self.assertEqual(self.get(KPIS).status_code, 200)

                # Finished once: from now on a missing store stays missing.
                self.clear()
                self.get(path)
                self.assertEqual(on_disk(self.dir), {})

    def test_g7_a_store_that_takes_no_schema_is_still_read(self) -> None:
        # A PostgreSQL role that may not create tables, for example.
        self.put_loaded()
        with mock.patch("session_analytics.api.server.apply_ddl", side_effect=RuntimeError("permission denied")):
            self.start()
            for path in READS:
                with self.subTest(read=path):
                    self.assertEqual(self.get(path).status_code, 200)
            self.assertTrue(self.reachable(CONFIG))
            self.assertTrue(self.reachable(STATUS))
            self.assertEqual(self.get(LISTING).json()["new"], 0)

    def test_g8_a_store_too_old_that_is_reached_late_is_refused_with_the_remedy(self) -> None:
        self.put_loaded()
        with contextlib.closing(Database.connect(self.dsn)) as db:
            db.execute("ALTER TABLE copilot_tool_result DROP COLUMN completed_at")
            db.commit()
        kept = self.scratch / "old.db"
        self.store.rename(kept)
        self.dir.rmdir()
        self.start()
        self.dir.mkdir()
        kept.rename(self.store)
        before = on_disk(self.dir)

        listing = self.get(LISTING)
        self.assertEqual(listing.status_code, 503)
        self.assertIn("completed_at", listing.json()["detail"])
        self.assertIn("ingest", listing.json()["detail"])
        with self.assertLogs("session_analytics.pipeline_jobs", "WARNING") as logged:
            self.assertFalse(self.reachable(STATUS))
        self.assertIn("completed_at", logged.output[0])
        self.assertFalse(self.reachable(CONFIG))
        self.assertEqual(on_disk(self.dir), before)


class TestBesideAWriter(_ApiCase):
    """Real processes: a store is read while a load writes it, and after one
    was killed."""

    @contextlib.contextmanager
    def writer(self, journal_mode: str, end: str) -> Iterator[subprocess.Popen]:
        marker = self.scratch / "spilled"
        marker.unlink(missing_ok=True)
        proc = subprocess.Popen(
            [sys.executable, "-c", WRITER, str(self.store), journal_mode, str(marker), end])
        try:
            deadline = time.monotonic() + WRITER_TIMEOUT_SECONDS
            while not marker.exists():
                self.assertIn(proc.poll(), (None, DIED), "the writer failed")
                self.assertLess(time.monotonic(), deadline, "the writer never spilled")
                time.sleep(POLL_SECONDS)
            yield proc
        finally:
            proc.wait(WRITER_TIMEOUT_SECONDS)

    def assert_reads(self, path: str) -> None:
        if path == KPIS:
            answer = self.get(KPIS)
            self.assertEqual(answer.status_code, 200, answer.text)
            self.assertEqual(answer.json()["totals"]["sessions"], 1)
        else:
            self.assertTrue(self.reachable(path))

    def test_g4_a_store_is_read_while_another_process_writes_it(self) -> None:
        for journal_mode, spilled_to in (("delete", self.store), ("wal", self.dir / "sa.db-wal")):
            for path in (KPIS, STATUS):
                with self.subTest(journal_mode=journal_mode, read=path):
                    self.clear()
                    self.put_loaded()
                    self.start()
                    with self.writer(journal_mode, "commit") as proc:
                        self.assertGreater(spilled_to.stat().st_size, SPILLED_BYTES)
                        self.assertIsNone(proc.poll())
                        self.assert_reads(path)
                    self.assertEqual(proc.returncode, 0)

    def test_g5_a_store_is_read_after_its_writer_was_killed(self) -> None:
        # The journal the writer left must be rolled back by the next
        # connection, and a read-only one may not: these reads would fail if
        # they were ever switched to SQLITE_MODE_RO.
        for path in (KPIS, STATUS):
            with self.subTest(read=path):
                self.clear()
                self.put_loaded()
                self.start()
                with self.writer("delete", "die") as proc:
                    pass
                self.assertEqual(proc.returncode, DIED)
                journal = self.dir / "sa.db-journal"
                self.assertGreater(journal.stat().st_size, 0)
                self.assert_reads(path)


if __name__ == "__main__":
    unittest.main()
