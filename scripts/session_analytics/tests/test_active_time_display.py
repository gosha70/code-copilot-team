from __future__ import annotations

import importlib.util
import unittest
from unittest import mock

from session_analytics import activity as A
from session_analytics import config as cfgmod
from session_analytics import constants as C
from session_analytics.api import dashboard
from session_analytics.ingest.pipeline import ingest
from session_analytics.judge import session_analysis as sa
from session_analytics.mcp import tools as T
from session_analytics.relational.db import Database
from session_analytics.tests.support import CLAUDE_CODE_ROOT, RegistryResetTestCase, packaged_config
from session_analytics.tests.test_session_analysis import _TUNING_OK, _CannedJudge

_FASTAPI = (
    importlib.util.find_spec("fastapi") is not None
    and importlib.util.find_spec("httpx") is not None
)

ROW = (
    f"SELECT active_seconds, gaps_measured, gaps_unstamped FROM {C.TBL_SESSION_ACTIVITY} "
    "WHERE session_id = ? AND idle_cutoff_seconds = ?"
)


class _Store(RegistryResetTestCase):
    def setUp(self) -> None:
        super().setUp()
        from session_analytics._register import register_all

        register_all()
        context = packaged_config()
        context.__enter__()
        self.addCleanup(context.__exit__, None, None, None)
        self.dsn = self.sqlite_dsn()
        ingest(dsn=self.dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT, full=True)
        self.db = Database.connect(self.dsn)
        self.addCleanup(self.db.close)
        (self.pk,) = self.db.query_one("SELECT MIN(id) FROM copilot_session")

    def add_session(self, name: str, active: float | None, cutoff: int = 900, negative: int = 0) -> int:
        self.db.execute(
            "INSERT INTO copilot_session (copilot, session_id, started_at) VALUES (?, ?, ?)",
            (C.COPILOT_CLAUDE_CODE, name, "2026-01-01T00:00:00+00:00"),
        )
        (pk,) = self.db.query_one("SELECT id FROM copilot_session WHERE session_id = ?", (name,))
        if active is not None:
            self.db.execute(
                f"INSERT INTO {C.TBL_SESSION_ACTIVITY} (session_id, idle_cutoff_seconds, active_seconds, "
                "gaps_measured, gaps_unstamped, gaps_negative) VALUES (?, ?, ?, ?, ?, ?)",
                (pk, cutoff, active, 3, 1, negative),
            )
        self.db.commit()
        return pk

    def listed(self, **kwargs) -> dict[int, dict]:
        return {s["id"]: s for s in T.search_sessions(self.db, **kwargs)}


class TestSessionActiveTime(_Store):
    def test_a_session_carries_the_figure_at_the_configured_cutoff(self) -> None:
        stored = self.db.query_one(ROW, (self.pk, 900))
        session = self.listed()[self.pk]
        self.assertEqual(session["active_seconds"], stored[0])
        self.assertEqual(session["active_cutoff_seconds"], 900)
        self.assertIsInstance(session["active_seconds"], float)

    def test_the_detail_says_what_the_figure_rests_on(self) -> None:
        stored = self.db.query_one(ROW, (self.pk, 900))
        detail = T.get_session_details(self.db, self.pk)
        self.assertEqual(detail["active_seconds"], stored[0])
        self.assertEqual(detail["active_cutoff_seconds"], 900)
        self.assertEqual((detail["active_gaps_measured"], detail["active_gaps_unstamped"]), (stored[1], stored[2]))

    def test_the_detail_carries_the_gaps_skipped_for_running_backwards(self) -> None:
        pk = self.add_session("backwards", 60.0, negative=3)
        detail = T.get_session_details(self.db, pk)
        self.assertEqual(
            (detail["active_gaps_measured"], detail["active_gaps_unstamped"], detail["active_gaps_negative"]),
            (3, 1, 3),
        )
        stored = self.db.query_one(
            f"SELECT gaps_negative FROM {C.TBL_SESSION_ACTIVITY} WHERE session_id = ? AND idle_cutoff_seconds = ?",
            (self.pk, 900),
        )
        self.assertEqual(T.get_session_details(self.db, self.pk)["active_gaps_negative"], stored[0])

    def test_a_session_with_no_row_at_the_cutoff_reads_null_never_zero(self) -> None:
        self.db.execute(f"DELETE FROM {C.TBL_SESSION_ACTIVITY}")
        self.db.commit()
        for session in (self.listed()[self.pk], T.get_session_details(self.db, self.pk)):
            self.assertIsNone(session["active_seconds"])
            self.assertIsNone(session["active_cutoff_seconds"])
        detail = T.get_session_details(self.db, self.pk)
        self.assertIsNone(detail["active_gaps_measured"])
        self.assertIsNone(detail["active_gaps_unstamped"])
        self.assertIsNone(detail["active_gaps_negative"])

    def test_a_zero_figure_is_a_figure(self) -> None:
        pk = self.add_session("no-gaps", 0.0)
        self.assertEqual(self.listed()[pk]["active_seconds"], 0.0)

    def test_a_cutoff_changed_after_the_last_backfill_reads_null_until_it_is_stored(self) -> None:
        with packaged_config({cfgmod.ENV_IDLE_CUTOFF: "300"}):
            self.assertIsNone(self.listed()[self.pk]["active_seconds"])
            A.ensure_activity(self.db)
            session = self.listed()[self.pk]
            self.assertEqual(session["active_cutoff_seconds"], 300)
            self.assertEqual(session["active_seconds"], self.db.query_one(ROW, (self.pk, 300))[0])
        self.assertEqual(self.listed()[self.pk]["active_cutoff_seconds"], 900)

    def test_the_list_sorts_by_active_time_with_unknown_last_either_way(self) -> None:
        self.db.execute(f"DELETE FROM {C.TBL_SESSION_ACTIVITY}")
        self.db.commit()
        low, high = self.add_session("low", 10.0), self.add_session("high", 500.0)
        unknown = self.add_session("none", None)

        def order(descending: bool) -> list[int]:
            return [
                s["id"] for s in T.search_sessions(self.db, sort="active_seconds", descending=descending, limit=50)
            ]

        for descending, known in ((True, [high, low]), (False, [low, high])):
            ids = order(descending)
            self.assertEqual(ids[:2], known)
            self.assertEqual(set(ids[2:]), {unknown, self.pk})

    def test_active_seconds_is_a_sort_the_list_accepts(self) -> None:
        self.assertIn("active_seconds", T.SESSION_SORT_COLUMNS)
        with self.assertRaises(T.UnknownSortError):
            T.search_sessions(self.db, sort="active")


class TestOverviewActiveTime(_Store):
    def test_the_average_is_over_the_sessions_that_have_a_figure(self) -> None:
        self.db.execute(f"DELETE FROM {C.TBL_SESSION_ACTIVITY}")
        self.db.commit()
        self.add_session("a", 100.0)
        self.add_session("b", 300.0)
        self.add_session("unknown", None)
        totals = dashboard.kpis(self.db)["totals"]
        self.assertEqual(totals["avg_active_seconds"], 200.0)
        self.assertEqual(totals["active_sessions"], 2)
        self.assertGreater(totals["sessions"], totals["active_sessions"])
        self.assertEqual(totals["active_cutoff_seconds"], 900)

    def test_it_is_null_when_no_session_has_a_figure(self) -> None:
        self.db.execute(f"DELETE FROM {C.TBL_SESSION_ACTIVITY}")
        self.db.commit()
        totals = dashboard.kpis(self.db)["totals"]
        self.assertIsNone(totals["avg_active_seconds"])
        self.assertEqual(totals["active_sessions"], 0)

    def test_a_figure_stored_at_another_cutoff_is_not_averaged_in(self) -> None:
        self.db.execute(f"DELETE FROM {C.TBL_SESSION_ACTIVITY}")
        self.db.commit()
        self.add_session("now", 120.0, cutoff=900)
        self.add_session("before", 9999.0, cutoff=300)
        self.assertEqual(dashboard.kpis(self.db)["totals"]["avg_active_seconds"], 120.0)

    def test_wall_clock_is_unchanged(self) -> None:
        wall = self.db.query_one("SELECT COALESCE(AVG(duration_seconds), 0) FROM copilot_session")[0]
        self.assertEqual(dashboard.kpis(self.db)["totals"]["avg_duration_seconds"], float(wall))


class TestJudgeFacts(_Store):
    def facts(self) -> str:
        transcript = sa.build_transcript(self.db, self.pk, max_chars=60000, per_turn_cap=1500)
        return sa.session_facts(self.db, self.pk, transcript)

    def test_the_facts_name_wall_clock_and_active_time(self) -> None:
        seconds = self.db.query_one(ROW, (self.pk, 900))[0]
        facts = self.facts()
        self.assertIn("duration (wall clock, first entry to last): ", facts)
        self.assertIn(f"active time (each gap capped at 15 min): {sa._fmt_duration(seconds)}; cost: ", facts)

    def test_a_session_without_a_figure_says_unknown(self) -> None:
        self.db.execute(f"DELETE FROM {C.TBL_SESSION_ACTIVITY}")
        self.db.commit()
        self.assertIn("active time (each gap capped at 15 min): unknown; cost: ", self.facts())

    def test_the_cutoff_in_the_facts_follows_the_config(self) -> None:
        with packaged_config({cfgmod.ENV_IDLE_CUTOFF: "300"}):
            A.ensure_activity(self.db)
            self.assertIn("each gap capped at 5 min", self.facts())
        with packaged_config({cfgmod.ENV_IDLE_CUTOFF: "90"}):
            self.assertIn("each gap capped at 90s", self.facts())


class TestTheCutoffIsAnArgument(_Store):
    def broken_config(self):
        broken = cfgmod.ConfigError("session-analytics.json is malformed")
        patches = (
            mock.patch.object(T, "load_config", side_effect=broken),
            mock.patch.object(dashboard, "load_config", side_effect=broken),
            mock.patch.object(sa, "load_config", side_effect=broken),
        )
        return patches

    def test_a_given_cutoff_is_read_without_touching_the_config(self) -> None:
        A.ensure_activity(self.db, 300)
        transcript = sa.build_transcript(self.db, self.pk, max_chars=60000, per_turn_cap=1500)
        first, second, third = self.broken_config()
        with first, second, third:
            self.assertEqual(self.listed(idle_cutoff_seconds=300)[self.pk]["active_cutoff_seconds"], 300)
            self.assertEqual(T.get_session_details(self.db, self.pk, idle_cutoff_seconds=300)["active_cutoff_seconds"], 300)
            self.assertEqual(dashboard.kpis(self.db, idle_cutoff_seconds=300)["totals"]["active_cutoff_seconds"], 300)
            facts = sa.session_facts(self.db, self.pk, transcript, idle_cutoff_seconds=300)
            self.assertIn("each gap capped at 5 min", facts)

    def test_without_a_cutoff_the_configured_one_is_read(self) -> None:
        first, second, third = self.broken_config()
        with first, self.assertRaises(cfgmod.ConfigError):
            T.search_sessions(self.db)
        with second, self.assertRaises(cfgmod.ConfigError):
            dashboard.kpis(self.db)
        with third, self.assertRaises(cfgmod.ConfigError):
            sa.session_facts(self.db, self.pk, sa.build_transcript(self.db, self.pk, max_chars=60000, per_turn_cap=1500))

    def test_a_given_cutoff_wins_over_the_configured_one(self) -> None:
        with packaged_config({cfgmod.ENV_IDLE_CUTOFF: "300"}):
            self.assertEqual(self.listed(idle_cutoff_seconds=900)[self.pk]["active_cutoff_seconds"], 900)
            self.assertEqual(dashboard.kpis(self.db, idle_cutoff_seconds=900)["totals"]["active_cutoff_seconds"], 900)

    def test_the_sort_reads_the_given_cutoff(self) -> None:
        self.db.execute(f"DELETE FROM {C.TBL_SESSION_ACTIVITY}")
        self.db.commit()
        low = self.add_session("low", 10.0, cutoff=300)
        high = self.add_session("high", 500.0, cutoff=300)
        ids = [s["id"] for s in T.search_sessions(self.db, sort="active_seconds", idle_cutoff_seconds=300, limit=50)]
        self.assertEqual(ids[:2], [high, low])


class TestOneCutoffThroughout(_Store):
    def stored_at(self, cutoff: int) -> int:
        return self.db.query_one(
            f"SELECT COUNT(*) FROM {C.TBL_SESSION_ACTIVITY} WHERE idle_cutoff_seconds = ?", (cutoff,)
        )[0]

    def test_ingest_stores_at_the_cutoff_it_is_given_not_the_configured_one(self) -> None:
        self.db.execute(f"DELETE FROM {C.TBL_SESSION_ACTIVITY}")
        self.db.commit()
        with packaged_config({cfgmod.ENV_IDLE_CUTOFF: "300"}):
            ingest(
                dsn=self.dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT,
                full=True, idle_cutoff_seconds=900,
            )
        self.assertGreater(self.stored_at(900), 0)
        self.assertEqual(self.stored_at(300), 0)

    def test_ingest_without_a_cutoff_stores_at_the_configured_one(self) -> None:
        self.db.execute(f"DELETE FROM {C.TBL_SESSION_ACTIVITY}")
        self.db.commit()
        with packaged_config({cfgmod.ENV_IDLE_CUTOFF: "300"}):
            ingest(dsn=self.dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT, full=True)
        self.assertGreater(self.stored_at(300), 0)
        self.assertEqual(self.stored_at(900), 0)

    def test_the_judge_is_told_the_cutoff_it_is_given(self) -> None:
        judge = _CannedJudge(_TUNING_OK)
        with packaged_config({cfgmod.ENV_IDLE_CUTOFF: "300"}):
            sa.analyze_session(
                self.db, self.pk, C.ANALYSIS_KIND_TUNING, judge=judge, force=True, idle_cutoff_seconds=900,
            )
        self.assertIn("active time (each gap capped at 15 min)", judge.prompts[0])
        self.assertNotIn("capped at 5 min", judge.prompts[0])


@unittest.skipUnless(_FASTAPI, "fastapi/httpx not installed; API tests skipped (covered in CI)")
class TestServerKeepsItsCutoff(_Store):
    def setUp(self) -> None:
        super().setUp()
        from fastapi.testclient import TestClient

        from session_analytics.api.server import create_app

        self.client = TestClient(create_app(self.dsn), base_url="http://127.0.0.1:8765")

    def sessions(self, **params) -> dict:
        return self.client.get("/api/sessions", params={"include_noise": "true", **params}).json()

    def test_the_list_carries_the_cutoff_even_when_the_page_has_no_figure(self) -> None:
        self.assertEqual(self.sessions()["active_cutoff_seconds"], 900)
        empty = self.sessions(limit=1, offset=1000)
        self.assertEqual(empty["sessions"], [])
        self.assertEqual(empty["active_cutoff_seconds"], 900)
        self.db.execute(f"DELETE FROM {C.TBL_SESSION_ACTIVITY}")
        self.db.commit()
        page = self.sessions()
        self.assertTrue(all(s["active_cutoff_seconds"] is None for s in page["sessions"]))
        self.assertEqual(page["active_cutoff_seconds"], 900)

    def test_a_config_changed_while_it_runs_does_not_change_what_it_reads(self) -> None:
        with packaged_config({cfgmod.ENV_IDLE_CUTOFF: "300"}):
            A.ensure_activity(self.db)
            self.assertEqual(self.sessions()["active_cutoff_seconds"], 900)
            detail = self.client.get(f"/api/sessions/{self.pk}").json()
            self.assertEqual(detail["active_cutoff_seconds"], 900)
            overview = self.client.get("/api/dashboard/kpis").json()
            self.assertEqual(overview["totals"]["active_cutoff_seconds"], 900)

    def test_the_ingest_it_starts_stores_at_its_cutoff(self) -> None:
        import time

        stats = mock.Mock(sessions_ingested=0, sessions_skipped=0, sessions_not_selected=0)
        with packaged_config({cfgmod.ENV_IDLE_CUTOFF: "300"}), mock.patch(
            "session_analytics.ingest.pipeline.ingest", return_value=stats
        ) as spy:
            r = self.client.post("/api/pipeline/run/ingest", json={"load": {"copilots": ["claude-code"]}})
            self.assertEqual(r.status_code, 200, r.text)
            for _ in range(100):
                job = self.client.get("/api/pipeline/status").json()["steps"][0]["job"]
                if job["state"] != "running":
                    break
                time.sleep(0.05)
            self.assertEqual(job["state"], "done", job)
        self.assertEqual(spy.call_args.kwargs["idle_cutoff_seconds"], 900)

    def test_the_judge_it_starts_is_told_the_cutoff_its_pages_show(self) -> None:
        from session_analytics.judge.registry import register_judge

        prompts: list[str] = []

        class _Fake:
            judge_id = "fake"

            def __init__(self, model: str = "") -> None:
                self._model = model or "fake-default"

            def rate_turn(self, ctx, rubric):  # pragma: no cover
                raise NotImplementedError

            def complete(self, prompt: str, *, timeout: int = 120) -> str:
                prompts.append(prompt)
                return _TUNING_OK

        register_judge("fake", _Fake)
        with packaged_config({cfgmod.ENV_IDLE_CUTOFF: "300"}):
            r = self.client.post(f"/api/sessions/{self.pk}/analysis/tuning", json={"judge": "fake:x"})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertIn("active time (each gap capped at 15 min)", prompts[0])


if __name__ == "__main__":
    unittest.main()
