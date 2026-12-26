# API tests via FastAPI TestClient. Run only when fastapi is importable (CI
# installs it for the API job); skips are logged, never silently passed.

from __future__ import annotations

import importlib.util
import json
import tempfile
import time as _time
import unittest
from pathlib import Path
from unittest import mock

from session_analytics import constants as C
from session_analytics.config import ENV_NOISE_MIN_DURATION
from session_analytics.ingest.pipeline import ingest
from session_analytics.routing_calibration import GATE_IDS

from session_analytics.tests.support import (
    CLAUDE_CODE_ROOT,
    FIXTURES,
    RegistryResetTestCase,
    packaged_config,
)

_FASTAPI = (
    importlib.util.find_spec("fastapi") is not None
    and importlib.util.find_spec("httpx") is not None
)


@unittest.skipUnless(_FASTAPI, "fastapi/httpx not installed; API tests skipped (covered in CI)")
class TestApi(RegistryResetTestCase):
    def setUp(self) -> None:
        super().setUp()
        # Register the full set (adapters + judges) so /api/config reflects the
        # real judge backends; create_app also calls register_all idempotently.
        from session_analytics._register import register_all
        register_all()
        # The fixture session is 5 seconds long, which the default noise
        # rule (#307) would hide from every list and aggregate. Turn the
        # duration rule off for this class; the turn-count and path rules
        # stay on, and test_sessions_exclude_noise_by_default exercises
        # them against an inserted probe.
        patcher = mock.patch.dict("os.environ", {ENV_NOISE_MIN_DURATION: "0"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.dsn = self.sqlite_dsn()
        ingest(dsn=self.dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT, full=True)
        from fastapi.testclient import TestClient

        from session_analytics.api.server import create_app

        # #103: point at an allowlisted host. TestClient defaults to
        # `Host: testserver`, which the Host guard (correctly) rejects —
        # `testserver` is deliberately NOT in the shipped allowlist.
        self.client = TestClient(create_app(self.dsn), base_url="http://127.0.0.1:8765")

    def test_health(self) -> None:
        r = self.client.get("/api/health")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["status"], "ok")

    def test_judge_models_answers_even_when_ollama_is_down(self) -> None:
        # Unreachable is an answer, never a 500: the Analysis page decides
        # what to offer from `reachable`. (Regression: the handler read the
        # Ollama URL off the wrong config object and crashed every call.)
        r = self.client.get("/api/judge/models")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("reachable", body)
        self.assertIsInstance(body["models"], list)
        self.assertTrue(body["url"].startswith("http"))

    # ── session-level analysis (#65 Phase 1) ──────────────────────────
    def _register_fake_judge(self, text: str, *, down: bool = False) -> None:
        from session_analytics.judge.contracts import JudgeTransportError
        from session_analytics.judge.registry import register_judge

        class _Fake:
            judge_id = "fake"

            def __init__(self, model: str = "") -> None:
                # Like the real backends: a blank model means the
                # backend's own default, and the label reports THAT.
                self._model = model or "fake-default"

            def rate_turn(self, ctx, rubric):  # pragma: no cover
                raise NotImplementedError

            def complete(self, prompt: str, *, timeout: int = 120) -> str:
                if down:
                    raise JudgeTransportError("connection refused")
                return text

        register_judge("fake", _Fake)

    def _session_id(self) -> int:
        return self.client.get("/api/sessions").json()["sessions"][0]["id"]

    def test_session_analysis_absent_then_generated(self) -> None:
        self._register_fake_judge(json.dumps({
            "summary": "ok", "findings": [{
                "category": "hooks", "severity": "low", "title": "t",
                "evidence_turns": [1], "explanation": "e", "recommendation": "r",
                "config_change": None,
            }],
        }))
        sid = self._session_id()
        r = self.client.get(f"/api/sessions/{sid}/analysis")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(set(body["kinds"]), set(C.ANALYSIS_KINDS))
        self.assertTrue(all(v is None for v in body["kinds"].values()))
        self.assertEqual(body["archive"]["archived_turns"], 0)
        self.assertEqual(body["archive"]["turns"], 6)

        r = self.client.post(
            f"/api/sessions/{sid}/analysis/tuning", json={"judge": "fake:x"}
        )
        self.assertEqual(r.status_code, 200, r.text)
        row = r.json()
        self.assertEqual(row["parse_status"], "ok")
        self.assertEqual(row["judge"], "fake:x")
        self.assertEqual(row["result"]["findings"][0]["category"], "hooks")
        self.assertEqual(row["transcript_source"], C.TRANSCRIPT_SOURCE_PREVIEW)

        # A judge given without a model is labelled with the model the
        # backend will actually call, never "(default)".
        r = self.client.post(
            f"/api/sessions/{sid}/analysis/efficiency", json={"judge": "fake"}
        )
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["judge"], "fake:fake-default")

        # Persisted: the GET now carries it.
        body = self.client.get(f"/api/sessions/{sid}/analysis").json()
        self.assertEqual(body["kinds"]["tuning"]["parse_status"], "ok")

    def test_session_analysis_bad_kind_and_unknown_judge(self) -> None:
        sid = self._session_id()
        self.assertEqual(
            self.client.post(f"/api/sessions/{sid}/analysis/vibes").status_code, 400
        )
        r = self.client.post(
            f"/api/sessions/{sid}/analysis/tuning", json={"judge": "nope:x"}
        )
        self.assertEqual(r.status_code, 400)
        self.assertEqual(
            self.client.post("/api/sessions/99999/analysis/tuning").status_code, 404
        )
        # An explicit judge must not skip the existence check: a paid
        # backend would otherwise be invoked before the foreign key fails.
        self._register_fake_judge("{}")
        r = self.client.post(
            "/api/sessions/99999/analysis/tuning", json={"judge": "fake:x"}
        )
        self.assertEqual(r.status_code, 404)

    def test_session_analysis_backend_down_is_503_with_guidance(self) -> None:
        self._register_fake_judge("", down=True)
        sid = self._session_id()
        r = self.client.post(
            f"/api/sessions/{sid}/analysis/coaching", json={"judge": "fake:x"}
        )
        self.assertEqual(r.status_code, 503)
        detail = r.json()["detail"]
        self.assertEqual(detail["prerequisite"], "judge")
        self.assertIn("fake:x", detail["error"])
        self.assertIn("run it again", detail["guidance"])

    def test_session_detail_carries_latency(self) -> None:
        sid = self._session_id()
        d = self.client.get(f"/api/sessions/{sid}").json()
        self.assertIn("latency", d)
        self.assertIn("latency_seconds", d["turns"][1])
        self.assertIsNone(d["turns"][0]["content"])

    def test_dashboard_kpis(self) -> None:
        r = self.client.get("/api/dashboard/kpis")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["totals"]["sessions"], 1)
        # E5: total cost + cost-per-session always present, NULL-safe (this
        # fixture ingests with no pricing kwarg → 0.0, never an error).
        self.assertEqual(r.json()["totals"]["total_cost_usd"], 0.0)
        self.assertEqual(r.json()["totals"]["cost_per_session"], 0.0)

    def test_dashboard_developers(self) -> None:
        # E1 (#65). The fixture is one machine, so this is also the
        # single-developer shape every real store returns today.
        r = self.client.get("/api/dashboard/developers")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["developer_count"], 1)
        self.assertTrue(body["is_single_developer"])
        self.assertEqual(len(body["developers"]), 1)
        self.assertIn("cost_usd", body["developers"][0])

    def test_dashboard_phase_process(self) -> None:
        # #301: descriptive only. The fixture store has no Pi source
        # root, so this also pins the "nothing to read" answer being
        # explicit rather than an empty-but-healthy-looking payload.
        r = self.client.get("/api/dashboard/phase-process")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("retention_cap", body)
        self.assertIn("absence_note", body)
        self.assertEqual(body["projects_with_history"], 0)
        # No grading vocabulary may appear in this payload at all.
        blob = json.dumps(body).lower()
        for banned in ("compliance", "violation", "conformance"):
            self.assertNotIn(banned, blob)
    def test_labels_correlation_and_predict_endpoints(self) -> None:
        # E10 label correlation + E4 predictions (#65). The fixture store
        # is tiny, so this also pins the small-sample refusals reaching
        # the wire: coverage present, estimates withheld, not faked.
        r = self.client.get("/api/labels/correlation")
        self.assertEqual(r.status_code, 200)
        self.assertIn("coverage", r.json())

        r = self.client.get("/api/labels/nonexistent_label/traces")
        self.assertEqual(r.status_code, 404)

        r = self.client.get("/api/predict/effort")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("base rate", body["basis"])
        self.assertFalse(body["turns"]["sufficient"])   # one fixture session
        self.assertIsNone(body["turns"]["median"])

        r = self.client.get("/api/predict/outcome")
        self.assertEqual(r.status_code, 200)
        self.assertIn("sessions_with_outcome", r.json())

    def test_dashboard_cost(self) -> None:
        r = self.client.get("/api/dashboard/cost")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("by_phase", body)
        self.assertIn("by_sentiment", body)

    def test_dashboard_benchmark(self) -> None:
        # E9 (#91): the correlation summary endpoint. Fresh ingest → nothing
        # linked yet; after link_benchmark_run the counters move.
        r = self.client.get("/api/dashboard/benchmark")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["sessions_total"], 1)
        self.assertEqual(body["sessions_linked"], 0)
        self.assertEqual(body["sessions_unlinked"], 1)
        self.assertEqual(body["distinct_benchmark_attempts"], 0)
        self.assertEqual(body["by_result"], [])  # E9 outcomes (#92): merged payload

        from session_analytics import correlate as cor
        from session_analytics.relational.db import Database
        from session_analytics.relational.store import (
            link_benchmark_run,
            upsert_benchmark_result,
        )

        db = Database.connect(self.dsn)
        try:
            sid = db.query_one(
                "SELECT session_id FROM copilot_session WHERE copilot = ?",
                (C.COPILOT_CLAUDE_CODE,),
            )[0]
            self.assertTrue(
                link_benchmark_run(db, C.COPILOT_CLAUDE_CODE, sid, "/runs/x/attempt-01")
            )
            upsert_benchmark_result(
                db, "/runs/x/attempt-01", cor.Score(result="pass", tests_passed=True),
                copilot=C.COPILOT_CLAUDE_CODE, session_id=sid, ingested_at="x",
            )
            # Store helpers no longer commit (caller-owned transaction, #92) —
            # commit here so the API's own connection sees the rows.
            db.commit()
        finally:
            db.close()

        r = self.client.get("/api/dashboard/benchmark")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["sessions_linked"], 1)
        self.assertEqual(body["sessions_unlinked"], 0)
        self.assertEqual(body["distinct_benchmark_attempts"], 1)
        self.assertEqual(len(body["by_result"]), 1)
        self.assertEqual(body["by_result"][0]["result"], "pass")
        self.assertEqual(body["by_result"][0]["linked_sessions"], 1)

    def test_sessions_list_and_detail(self) -> None:
        r = self.client.get("/api/sessions")
        self.assertEqual(r.status_code, 200)
        sessions = r.json()["sessions"]
        self.assertEqual(len(sessions), 1)
        sid = sessions[0]["id"]
        self.assertIn("cost_usd", sessions[0])  # E5: present even when NULL

        r = self.client.get(f"/api/sessions/{sid}")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(r.json()["turns"]), 6)
        self.assertIn("cost_usd", r.json())

        self.assertEqual(self.client.get("/api/sessions/99999").status_code, 404)

    def _insert_probe(self) -> int:
        from session_analytics.relational.db import Database

        conn = Database.connect(self.dsn)
        try:
            conn.execute(
                "INSERT INTO copilot_session (copilot, session_id, project_path, turn_count, "
                "tool_call_count, error_count, duration_seconds, started_at, developer_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
                (C.COPILOT_CLAUDE_CODE, "probe-1", "/private/var/folders/x/cct-probe.q",
                 2, 0, 0, 4, "2026-09-01T00:00:00Z", C.DEFAULT_DEVELOPER_ID),
            )
            conn.commit()
            return int(conn.query_one("SELECT MAX(id) FROM copilot_session")[0])
        finally:
            conn.close()

    def test_sessions_exclude_noise_by_default(self) -> None:
        # #307: a probe session is hidden from the list, counted in
        # excluded_noise, shown with include_noise=1, and still reachable
        # by id — the filter is for lists and aggregates only.
        probe_id = self._insert_probe()
        body = self.client.get("/api/sessions").json()
        self.assertEqual([s["id"] for s in body["sessions"] if s["id"] == probe_id], [])
        self.assertEqual(body["excluded_noise"], 1)
        self.assertFalse(body["include_noise"])
        shown = self.client.get("/api/sessions", params={"include_noise": "true"}).json()
        self.assertIn(probe_id, [s["id"] for s in shown["sessions"]])
        self.assertEqual(self.client.get(f"/api/sessions/{probe_id}").status_code, 200)
        # Aggregates agree with the list.
        kpis = self.client.get("/api/dashboard/kpis").json()["totals"]
        self.assertEqual(kpis["sessions"], 1)
        self.assertEqual(kpis["excluded_noise"], 1)
        status = self.client.get("/api/pipeline/status").json()
        self.assertEqual((status["counts"]["sessions"], status["counts"]["excluded_noise"]), (1, 1))
        effort = self.client.get("/api/predict/effort").json()
        self.assertEqual(effort["sessions"], 1)
        # Every other dashboard source excludes the same session: give the
        # probe a developer, an error, a priced turn and a label, and none
        # of them may surface.
        from session_analytics.relational.db import Database

        conn = Database.connect(self.dsn)
        try:
            conn.execute(
                "UPDATE copilot_session SET developer_id = ? WHERE id = ?", ("probe-dev", probe_id)
            )
            conn.execute(
                "INSERT INTO copilot_error (session_id, error_type, tool_name, error_message) "
                "VALUES (?, ?, ?, ?)", (probe_id, "ProbeError", "bash", "boom"),
            )
            conn.execute(
                "INSERT INTO copilot_turn (session_id, sequence_num, role, model, cost_usd) "
                "VALUES (?, ?, ?, ?, ?)", (probe_id, 0, C.ROLE_USER, "m", 9.5),
            )
            turn_id = int(conn.query_one("SELECT MAX(id) FROM copilot_turn")[0])
            conn.execute(
                "INSERT INTO heuristic_label (turn_id, rubric_name, sentiment, user_gives_command, "
                "parse_status) VALUES (?, ?, ?, ?, ?)",
                (turn_id, "heuristic-v1", "NEUTRAL", True, "ok"),
            )
            conn.commit()
        finally:
            conn.close()
        devs = self.client.get("/api/dashboard/developers").json()
        self.assertNotIn("probe-dev", [d["developer_id"] for d in devs["developers"]])
        errors = self.client.get("/api/resources/recent-errors").json()["errors"]
        self.assertNotIn("ProbeError", [e["error_type"] for e in errors])
        cost = self.client.get("/api/dashboard/cost").json()
        self.assertEqual(sum(p["cost_usd"] for p in cost["by_phase"]), 0.0)
        self.assertEqual(cost["by_sentiment"], [])
        labels = self.client.get("/api/dashboard/labels").json()["labels"]
        self.assertEqual(sum(l["total"] for l in labels), 0)
        # A store with only noise is NOT "done" loading: the probe alone
        # would show "Re-run load sessions" to someone who loaded nothing.
        from session_analytics.relational.db import Database as _Db

        conn = _Db.connect(self.dsn)
        try:
            conn.execute(
                "UPDATE copilot_session SET project_path = ? WHERE id <> ?",
                ("/tmp/cct-probe.demo", probe_id),
            )
            conn.commit()
        finally:
            conn.close()
        status = self.client.get("/api/pipeline/status").json()
        ingest = next(s for s in status["steps"] if s["id"] == "ingest")
        self.assertEqual((status["counts"]["sessions"], status["counts"]["excluded_noise"]), (0, 2))
        self.assertFalse(ingest["done"])

    def test_graph_node_counts_unopenable_store_is_503_with_guidance(self) -> None:
        # A kuzu path that is a directory (a real misconfiguration seen
        # on a host) must answer 503 + guidance, never an unhandled 500:
        # a 500 escapes without CORS headers and the browser reports the
        # whole API as unreachable (F10).
        import importlib.util
        import tempfile

        if importlib.util.find_spec("kuzu") is None:
            self.skipTest("kuzu not installed")
        from fastapi.testclient import TestClient

        from session_analytics.api.server import create_app

        client = TestClient(
            create_app(self.dsn, kuzu_path=tempfile.mkdtemp()),
            base_url="http://127.0.0.1:8765",
        )
        r = client.get("/api/graph/node-counts")
        self.assertEqual(r.status_code, 503, r.text)
        detail = r.json()["detail"]
        self.assertEqual(detail["prerequisite"], "graph")
        self.assertIn("CCT_SA_KUZU_PATH", detail["guidance"])

    def test_pipeline_status_says_when_the_store_did_not_answer(self) -> None:
        # Zero counts from an unreachable store are not "0 sessions".
        from fastapi.testclient import TestClient

        from session_analytics.api.server import create_app

        good = self.client.get("/api/pipeline/status").json()
        self.assertTrue(good["store_reachable"])
        bad = TestClient(
            create_app("sqlite:////nonexistent-dir/for-sure/x.db"),
            base_url="http://127.0.0.1:8765",
        ).get("/api/pipeline/status").json()
        self.assertFalse(bad["store_reachable"])
        self.assertEqual(bad["counts"]["sessions"], 0)

    def test_judge_runs_and_agreement_over_http(self) -> None:
        # #313: a named run through the API, listed, and compared.
        from session_analytics.judge.registry import register_judge
        from session_analytics.tests.test_judge_validation import _Judge

        register_judge("fakev", lambda model="": _Judge())
        r = self.client.post("/api/analyze", json={"judge": "fakev:x", "limit": 50})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual(r.json()["rubric_name"], "heuristic-v1")
        r = self.client.post("/api/analyze", json={
            "judge": "fakev:x", "limit": 50, "rubric_name": "rerun",
            "only_labelled_by": "heuristic-v1",
        })
        self.assertEqual(r.status_code, 200, r.text)
        self.assertEqual((r.json()["rubric_name"], r.json()["labeled"]), ("rerun", 4))
        runs = self.client.get("/api/judge/runs").json()
        self.assertEqual([x["name"] for x in runs["rubrics"]], ["heuristic-v1", "rerun"])
        # The funnel counts the packaged rubric's run only — a rerun must
        # not double "Labelled turns".
        self.assertEqual(self.client.get("/api/pipeline/status").json()["counts"]["labels"], 4)
        rep = self.client.get("/api/judge/agreement", params={"a": "heuristic-v1", "b": "rubric:rerun"}).json()
        self.assertEqual(rep["turns_shared"], 4)
        self.assertEqual(len(rep["labels"]), 11)   # the nine and the two claim labels (#649)
        self.assertEqual(
            self.client.get("/api/judge/agreement", params={"a": "robot:x", "b": "rerun"}).status_code, 400
        )
        self.assertEqual(
            self.client.post("/api/analyze", json={"judge": "fakev:x", "only_labelled_by": "robot:x"}).status_code, 400
        )

    def test_dashboard_latency(self) -> None:
        r = self.client.get("/api/dashboard/latency")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertGreater(body["measured_turns"], 0)
        self.assertEqual(body["sessions"], 1)
        self.assertIsNotNone(body["p50"])
        self.assertEqual(body["by_copilot"][0]["copilot"], C.COPILOT_CLAUDE_CODE)
        self.assertIn("basis", body)

    def test_search_endpoint(self) -> None:
        # E10 Slice A (#98): substring search over archived trace text.
        from session_analytics import archive as arch
        from session_analytics.config import ProjectIdRule, ProjectOverride

        r = self.client.get("/api/search", params={"q": "anything"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["results"], [])  # nothing archived yet

        arch.archive(
            dsn=self.dsn,
            copilots=[C.COPILOT_CLAUDE_CODE],
            root=CLAUDE_CODE_ROOT,
            projects={"demo-project": ProjectOverride(trace_archive=True)},
            project_id_rules=(ProjectIdRule(match="/repo/demo", id="demo-project"),),
            full=True,
        )
        r = self.client.get("/api/search", params={"q": "e", "limit": 3})
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertLessEqual(len(body["results"]), 3)
        if body["results"]:
            self.assertIn("snippet", body["results"][0])
            self.assertIn("session_ref", body["results"][0])

        # Empty query → 400, not an empty result set.
        r = self.client.get("/api/search", params={"q": "  "})
        self.assertEqual(r.status_code, 400)

    # ── the sessions list's filters (#371 A2) ──────────────────────────
    def _list(self, **params):
        r = self.client.get("/api/sessions", params={"limit": 100, **params})
        self.assertEqual(r.status_code, 200, r.text)
        return r.json()

    def _insert_session(self, **over) -> int:
        """A second, real-looking session beside the fixture's, so a filter
        has something to keep and something to drop."""
        from session_analytics.relational.db import Database

        row = dict(
            copilot=C.COPILOT_CLAUDE_CODE, session_id="s-2", project_path="/repo/other",
            model="claude-haiku-4-5", turn_count=8, tool_call_count=0, error_count=0,
            duration_seconds=90, started_at="2026-09-22T23:59:00.000Z",
            developer_id="someone-else",
        )
        row.update(over)
        conn = Database.connect(self.dsn)
        try:
            conn.execute(
                "INSERT INTO copilot_session (copilot, session_id, project_path, model, turn_count, "
                "tool_call_count, error_count, duration_seconds, started_at, developer_id) "
                "VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)",
                tuple(row[k] for k in ("copilot", "session_id", "project_path", "model", "turn_count",
                                       "tool_call_count", "error_count", "duration_seconds",
                                       "started_at", "developer_id")),
            )
            conn.commit()
            return int(conn.query_one("SELECT MAX(id) FROM copilot_session")[0])
        finally:
            conn.close()

    def _ids(self, body) -> list[int]:
        return sorted(s["id"] for s in body["sessions"])

    def test_sessions_filters_narrow_and_combine(self) -> None:
        fixture = self._session_id()
        other = self._insert_session()
        both = sorted([fixture, other])
        self.assertEqual(self._ids(self._list()), both)
        # developer, model (case-insensitive), tool: each keeps one side.
        self.assertEqual(self._ids(self._list(developer="someone-else")), [other])
        self.assertEqual(self._ids(self._list(model="CLAUDE-OPUS-4-8")), [fixture])
        self.assertEqual(self._ids(self._list(tool="bash")), [fixture])
        self.assertEqual(self._ids(self._list(tool="no-such-tool")), [])
        # AND: a filter that keeps the fixture and one that drops it.
        self.assertEqual(self._ids(self._list(tool="bash", developer="someone-else")), [])
        self.assertEqual(self._ids(self._list(tool="bash", model="claude-opus-4-8")), [fixture])
        # Every filter is echoed into the excluded count, not only the list.
        probe = self._insert_probe()
        self.assertEqual(self._list()["excluded_noise"], 1)
        self.assertEqual(self._list(tool="bash")["excluded_noise"], 0)
        self.assertEqual(self._list(developer=C.DEFAULT_DEVELOPER_ID)["excluded_noise"], 1)
        self.assertNotIn(probe, self._ids(self._list(include_noise=False)))

    def test_sessions_date_to_includes_the_whole_day(self) -> None:
        # A session at 23:59 on the named day matches; one at 00:00 the
        # next day does not. The fixture is on 2026-05-29.
        late = self._insert_session(session_id="late", started_at="2026-09-22T23:59:00.000Z")
        early_next = self._insert_session(session_id="next", started_at="2026-09-23T00:00:00.000Z")
        got = self._ids(self._list(date_to="2026-09-22"))
        self.assertIn(late, got)
        self.assertNotIn(early_next, got)
        self.assertIn(early_next, self._ids(self._list(date_to="2026-09-23")))
        self.assertEqual(self._ids(self._list(date_from="2026-09-23")), [early_next])
        # A full timestamp is accepted as given; a malformed date is a 400,
        # like an unknown tag or label, never a text comparison.
        self.assertEqual(self._ids(self._list(date_from="2026-09-22T23:59:00Z")), [late, early_next])
        for bad in ("not-a-date", "2026-13-01", "22/09/2026"):
            r = self.client.get("/api/sessions", params={"date_to": bad})
            self.assertEqual(r.status_code, 400, bad)
            self.assertIn("date_to", r.json()["detail"])
        self.assertEqual(self.client.get("/api/sessions", params={"date_from": "x"}).status_code, 400)

    def test_sessions_cost_filters_read_the_priced_subtotal(self) -> None:
        # The fixture's turns carry no price: its cost is unknown, and an
        # unknown cost matches neither bound (never treated as zero).
        fixture = self._session_id()
        self.assertEqual(self._ids(self._list(min_cost=0)), [])
        self.assertEqual(self._ids(self._list(max_cost=1000)), [])
        from session_analytics.relational.db import Database

        conn = Database.connect(self.dsn)
        try:
            conn.execute(
                "UPDATE copilot_turn SET cost_usd = 0.25 WHERE session_id = ? AND sequence_num = 1",
                (fixture,),
            )
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(self._ids(self._list(min_cost=0.2)), [fixture])
        self.assertEqual(self._ids(self._list(min_cost=0.3)), [])
        self.assertEqual(self._ids(self._list(max_cost=0.3)), [fixture])

    def test_sessions_label_filter_is_the_packaged_rubric_on_any_turn(self) -> None:
        from session_analytics.relational.db import Database

        from session_analytics.judge.rubric import load_rubric

        fixture = self._session_id()
        self.assertEqual(self._ids(self._list(label="rework_detected")), [])
        # The name the packaged rubric's rows are REALLY stored under, read
        # from the rubric, not typed here: a test that repeats a wrong
        # constant would pass against a filter that matches nothing real.
        packaged = load_rubric().name
        self.assertEqual(packaged, "heuristic-v1")
        conn = Database.connect(self.dsn)
        try:
            turn_id = conn.query_one(
                "SELECT id FROM copilot_turn WHERE session_id = ? AND sequence_num = 3", (fixture,)
            )[0]
            # One turn, the packaged rubric, the boolean true.
            conn.execute(
                f"INSERT INTO {C.TBL_HEURISTIC_LABEL} (turn_id, rubric_name, rework_detected, "
                "user_corrects_agent, judge_id, judge_model) VALUES (?, ?, ?, ?, 'j', 'm')",
                (turn_id, packaged, True, False),
            )
            # The same boolean under a NAMED run must not count (out of scope).
            conn.execute(
                f"INSERT INTO {C.TBL_HEURISTIC_LABEL} (turn_id, rubric_name, rework_detected, "
                "user_corrects_agent, judge_id, judge_model) VALUES (?, ?, ?, ?, 'j', 'm')",
                (turn_id, "experimental", False, True),
            )
            conn.commit()
        finally:
            conn.close()
        self.assertEqual(self._ids(self._list(label="rework_detected")), [fixture])
        self.assertEqual(self._ids(self._list(label="user_corrects_agent")), [])
        r = self.client.get("/api/sessions", params={"label": "sentiment"})
        self.assertEqual(r.status_code, 400)
        self.assertIn("rework_detected", r.json()["detail"])
        r = self.client.get("/api/sessions", params={"tag": "bogus"})
        self.assertEqual(r.status_code, 400)

    def test_sessions_facets_follow_the_list_and_omit_blanks(self) -> None:
        # A session with a blank model and developer is listed, but blanks
        # are not offered as filter values.
        blank = self._insert_session(session_id="blank", model="", developer_id="")
        facets = self._list()["facets"]
        self.assertIn(blank, self._ids(self._list()))
        self.assertEqual(facets["developers"], [C.DEFAULT_DEVELOPER_ID])
        self.assertEqual(facets["models"], ["claude-opus-4-8"])
        self.assertEqual(facets["tools"], ["bash", "file_read"])
        self.assertEqual(list(facets["labels"]), list(C.LABEL_BOOL_NAMES))
        # A noise session's values join the facets only when the list shows
        # noise too: the same population as the rows.
        self._insert_session(
            session_id="probe-2", project_path="/private/var/folders/x/cct-probe.q",
            turn_count=2, developer_id="probe-dev",
        )
        self.assertEqual(self._list()["facets"]["developers"], [C.DEFAULT_DEVELOPER_ID])
        self.assertEqual(
            self._list(include_noise=True)["facets"]["developers"],
            [C.DEFAULT_DEVELOPER_ID, "probe-dev"],
        )

    def test_search_reports_coverage_under_the_noise_policy(self) -> None:
        from session_analytics import archive as arch
        from session_analytics.config import ProjectIdRule, ProjectOverride

        body = self.client.get("/api/search", params={"q": "anything"}).json()
        self.assertEqual(body["results"], [])
        self.assertEqual(body["coverage"]["archived_sessions"], 0)
        self.assertEqual(body["coverage"]["archived_turns"], 0)
        self.assertEqual(body["coverage"]["eligible_sessions"], 1)
        arch.archive(
            dsn=self.dsn, copilots=[C.COPILOT_CLAUDE_CODE], root=CLAUDE_CODE_ROOT,
            projects={"demo-project": ProjectOverride(trace_archive=True)},
            project_id_rules=(ProjectIdRule(match="/repo/demo", id="demo-project"),),
            full=True,
        )
        body = self.client.get("/api/search", params={"q": "tests"}).json()
        self.assertEqual(body["coverage"]["archived_sessions"], 1)
        self.assertGreater(body["coverage"]["archived_turns"], 0)
        # A probe session is noise: neither its coverage nor its hits count.
        self._insert_probe()
        body = self.client.get("/api/search", params={"q": "tests"}).json()
        self.assertEqual(body["coverage"]["eligible_sessions"], 1)

    def test_settings_does_not_leak_dsn(self) -> None:
        r = self.client.get("/api/settings")
        self.assertEqual(r.status_code, 200)
        body = r.text
        self.assertNotIn(self.dsn, body)  # raw DSN must never be returned
        self.assertEqual(r.json()["dsn_dialect"], "sqlite")

    def test_test_connection_failure_leaks_nothing(self) -> None:
        # #100: the failure payload must be curated constants only — asserted
        # over the RAW response body, so a leak through any field is caught.
        marker = "s3cret-host.example.internal"
        r = self.client.post(
            "/api/settings/test-connection",
            json={"dsn": f"mysql://user:pw@{marker}:3306/db"},
        )
        self.assertEqual(r.status_code, 200)
        self.assertNotIn(marker, r.text)
        body = r.json()
        self.assertFalse(body["ok"])
        self.assertIn(body["error_code"], C.PROBE_ERROR_MESSAGES)
        self.assertEqual(body["error"], C.PROBE_ERROR_MESSAGES[body["error_code"]])

    def test_test_connection(self) -> None:
        r = self.client.post("/api/settings/test-connection", json={"dsn": self.dsn})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        self.assertEqual(r.json()["sessions"], 1)

    def test_pipeline_sessions_lists_what_load_would_read_and_the_pick_narrows_it(self) -> None:
        # The Analysis page's selection table (the owner's per-session
        # selection requirement): what is under the source roots, newest
        # first, with sizes and loaded state; then the same body narrows
        # what the ingest step reads.
        import time

        from session_analytics.config import ENV_SOURCE_PREFIX

        with mock.patch.dict(
            "os.environ", {ENV_SOURCE_PREFIX + "CLAUDE_CODE": str(CLAUDE_CODE_ROOT)}
        ):
            listing = self.client.get("/api/pipeline/sessions", params={"copilot": "claude-code"})
            self.assertEqual(listing.status_code, 200)
            body = listing.json()
            self.assertEqual(body["total"], 1)
            self.assertTrue(body["sessions"][0]["loaded"])  # setUp ingested it
            # A loaded row carries the store id, so the load table can link
            # to the session page instead of dead-ending at "loaded".
            self.assertIsInstance(body["sessions"][0]["store_id"], int)
            self.assertGreater(body["total_bytes"], 0)
            sid = body["sessions"][0]["session_id"]
            self.assertEqual(
                self.client.get("/api/pipeline/sessions", params={"since": "2100-01-01"}).json()["total"], 0
            )
            self.assertEqual(
                self.client.get("/api/pipeline/sessions", params={"since": "soon"}).status_code, 400
            )
            # An ingest narrowed to an id that is not there loads nothing and
            # says why; the pick of the real id loads it.
            messages = []
            for pick in ("nope", sid):
                r = self.client.post(
                    "/api/pipeline/run/ingest",
                    json={"load": {"copilots": ["claude-code"], "session_ids": [pick]}},
                )
                self.assertEqual(r.status_code, 200, r.text)
                for _ in range(100):
                    job = self.client.get("/api/pipeline/status").json()["steps"][0]["job"]
                    if job["state"] != "running":
                        break
                    time.sleep(0.05)
                self.assertEqual(job["state"], "done", job)
                messages.append(job["message"])
            self.assertIn("ingested 0 sessions", messages[0])
            self.assertIn("1 outside the selection", messages[0])
            self.assertIn("1 already up to date", messages[1])

    def test_judge_step_runs_as_a_job_with_progress_and_says_why_it_failed(self) -> None:
        # The judge used to run inside the request with nothing to show
        # until it returned. It is now a pipeline job: every turn is
        # written as it arrives, the status carries done/total, ok/failed
        # and the last failure's reason, and the final message says what
        # was labelled with which judge.
        import time

        from session_analytics.judge.contracts import PARSE_BACKEND_ERROR, TurnLabels
        from session_analytics.judge.registry import register_judge

        class _Flaky:
            judge_id = "flaky"

            def __init__(self, model: str = "") -> None:
                self._model = model or "m"

            def rate_turn(self, ctx, rubric):
                # user turns answer; assistant turns fail like a dead backend
                if ctx.role == "user":
                    return TurnLabels(
                        bool_labels={l: False for l in rubric.bool_labels}, sentiment="NEUTRAL",
                        interaction_quality=3, judge_id=self.judge_id, judge_model=self._model,
                    )
                return TurnLabels(
                    bool_labels={l: None for l in rubric.bool_labels}, sentiment=None,
                    interaction_quality=None, parse_status=PARSE_BACKEND_ERROR,
                    judge_id=self.judge_id, judge_model=self._model,
                    metadata={"error": "HTTP 404: model 'm' not found"},
                )

            def complete(self, prompt, *, timeout=120):  # pragma: no cover
                raise NotImplementedError

        register_judge("flaky", _Flaky)
        self.assertEqual(
            self.client.post("/api/pipeline/run/judge", json={"judge": {"judge": "nope:x"}}).status_code,
            400,
        )
        r = self.client.post("/api/pipeline/run/judge", json={"judge": {"judge": "flaky:m", "limit": 4}})
        self.assertEqual(r.status_code, 200, r.text)
        for _ in range(200):
            job = next(x for x in self.client.get("/api/pipeline/status").json()["steps"] if x["id"] == "judge")["job"]
            if job["state"] != "running":
                break
            time.sleep(0.05)
        self.assertEqual(job["state"], "done", job)
        prog = job["progress"]
        self.assertEqual((prog["total"], prog["labeled"]), (4, 4))
        self.assertEqual(prog["parse_ok"] + prog["parse_failed"], 4)
        self.assertGreater(prog["parse_failed"], 0)
        self.assertEqual(prog["last_error"], "HTTP 404: model 'm' not found")
        self.assertEqual(prog["judge"], "flaky:m")
        self.assertIn("with flaky:m", job["message"])
        self.assertIn("of 4 turns", job["message"])
        self.assertIn("last: HTTP 404", job["message"])
        # Failed rows are written too (attempted, not labelled), so the
        # funnel can say "N judge attempts failed" with a reason on hand.
        counts = self.client.get("/api/pipeline/status").json()["counts"]
        self.assertEqual(counts["labels"] + counts["label_failures"], 4)
        # The configured judge is reported once, for both pages to show.
        conf = self.client.get("/api/judge/models").json()["configured"]
        self.assertIn(conf["source"], ("settings", "packaged default"))
        self.assertTrue(conf["spec"])

    def test_a_selection_scopes_the_judge_and_never_widens(self) -> None:
        # Two loaded sessions; a scoped judge run must see ONLY the
        # selected one, and a selection that resolves to nothing must
        # refuse — never fall back to the whole store.
        from session_analytics.judge.contracts import TurnLabels
        from session_analytics.judge.registry import register_judge
        from session_analytics.relational.db import Database

        ingest(
            dsn=self.dsn,
            copilots=[C.COPILOT_AIDER],
            root=FIXTURES / "aider",
            full=True,
        )
        db = Database.connect(self.dsn)
        try:
            rows = db.query(
                "SELECT id, session_id FROM copilot_session ORDER BY id"
            )
            self.assertGreaterEqual(len(rows), 2)
            target_id, target_ref = int(rows[0][0]), str(rows[0][1])
            other_id = int(rows[1][0])
            target_turns = {
                int(r[0])
                for r in db.query(
                    "SELECT id FROM copilot_turn WHERE session_id = ?",
                    (target_id,),
                )
            }
            other_turns = {
                int(r[0])
                for r in db.query(
                    "SELECT id FROM copilot_turn WHERE session_id = ?",
                    (other_id,),
                )
            }
        finally:
            db.close()

        seen: list[int] = []

        class _Recorder:
            judge_id = "rec"

            def __init__(self, model: str = "") -> None:
                self._model = model or "m"

            def rate_turn(self, ctx, rubric):
                seen.append(ctx.turn_id)
                return TurnLabels(
                    bool_labels={l: False for l in rubric.bool_labels},
                    sentiment="NEUTRAL",
                    interaction_quality=3,
                    judge_id=self.judge_id,
                    judge_model=self._model,
                )

            def complete(self, prompt, *, timeout=120):  # pragma: no cover
                raise NotImplementedError

        register_judge("rec", _Recorder)

        def run(sessions: list[str]) -> dict:
            r = self.client.post(
                "/api/pipeline/run/judge",
                json={"judge": {"judge": "rec:m"}, "sessions": sessions},
            )
            self.assertEqual(r.status_code, 200, r.text)
            for _ in range(200):
                job = next(
                    x
                    for x in self.client.get("/api/pipeline/status").json()["steps"]
                    if x["id"] == "judge"
                )["job"]
                if job["state"] != "running":
                    return job
                _time.sleep(0.05)
            return job

        job = run([target_ref])
        self.assertEqual(job["state"], "done", job)
        self.assertTrue(seen, "the judge was never called")
        self.assertTrue(
            set(seen) <= target_turns,
            f"judge saw turns outside the selection: {sorted(set(seen) - target_turns)}",
        )
        self.assertFalse(set(seen) & other_turns)

        # No resolution → refusal, and the model is never called.
        seen.clear()
        job = run(["not-loaded-ref"])
        self.assertEqual(job["state"], "failed", job)
        self.assertIn("none of the selected sessions are loaded", job["message"])
        self.assertIn("not-loaded-ref", job["message"])
        self.assertEqual(seen, [])

    def test_a_selection_spends_the_judge_cap_per_session(self) -> None:
        # Each selected session gets its OWN turn budget: the old shared
        # pool let a big first session eat the cap and left the rest
        # unlabelled (the owner saw "kpis computed for 1 of 2").
        from session_analytics.judge.contracts import TurnLabels
        from session_analytics.judge.registry import register_judge
        from session_analytics.relational.db import Database

        ingest(
            dsn=self.dsn,
            copilots=[C.COPILOT_AIDER],
            root=FIXTURES / "aider",
            full=True,
        )
        db = Database.connect(self.dsn)
        try:
            # The two sessions with the most turns, so each has more
            # judgeable turns than the cap and the cap is the binding part.
            top = db.query(
                "SELECT s.id, s.session_id, COUNT(t.id) AS n FROM copilot_session s "
                "JOIN copilot_turn t ON t.session_id = s.id "
                "GROUP BY s.id ORDER BY n DESC LIMIT 2"
            )
            self.assertEqual(len(top), 2, top)
            ids = [int(r[0]) for r in top]
            refs = [str(r[1]) for r in top]
        finally:
            db.close()

        class _Tally:
            judge_id = "tally"

            def __init__(self, model: str = "") -> None:
                self._model = model or "m"

            def rate_turn(self, ctx, rubric):
                return TurnLabels(
                    bool_labels={l: False for l in rubric.bool_labels},
                    sentiment="NEUTRAL",
                    interaction_quality=3,
                    judge_id=self.judge_id,
                    judge_model=self._model,
                )

            def complete(self, prompt, *, timeout=120):  # pragma: no cover
                raise NotImplementedError

        register_judge("tally", _Tally)
        r = self.client.post(
            "/api/pipeline/run/judge",
            json={"judge": {"judge": "tally:m", "limit": 5}, "sessions": refs},
        )
        self.assertEqual(r.status_code, 200, r.text)
        for _ in range(200):
            job = next(
                x
                for x in self.client.get("/api/pipeline/status").json()["steps"]
                if x["id"] == "judge"
            )["job"]
            if job["state"] != "running":
                break
            _time.sleep(0.05)
        self.assertEqual(job["state"], "done", job)
        db = Database.connect(self.dsn)
        try:
            counts = dict(
                db.query(
                    "SELECT t.session_id, COUNT(*) FROM heuristic_label h "
                    "JOIN copilot_turn t ON t.id = h.turn_id GROUP BY t.session_id"
                )
            )
        finally:
            db.close()
        per_session = [int(counts.get(sid, 0)) for sid in ids]
        for sid, n in zip(ids, per_session):
            self.assertGreater(n, 0, f"session {sid} got no labels: {per_session}")
            self.assertLessEqual(n, 5, f"session {sid} exceeded its cap: {per_session}")

    def test_a_judge_that_labels_nothing_fails_the_step(self) -> None:
        # A missing model made every judge call 404 and the step still
        # reported "done, 0 labelled" — a success report for work that was
        # not done. Zero labels out of a non-zero attempt count is a
        # failure, with the last reason in the message.
        from session_analytics.judge.contracts import PARSE_BACKEND_ERROR, TurnLabels
        from session_analytics.judge.registry import register_judge

        class _Dead:
            judge_id = "dead"

            def __init__(self, model: str = "") -> None:
                self._model = model or "m"

            def rate_turn(self, ctx, rubric):
                return TurnLabels(
                    bool_labels={l: None for l in rubric.bool_labels},
                    sentiment=None,
                    interaction_quality=None,
                    parse_status=PARSE_BACKEND_ERROR,
                    judge_id=self.judge_id,
                    judge_model=self._model,
                    metadata={"error": "HTTP 404: model 'm' not found"},
                )

            def complete(self, prompt, *, timeout=120):  # pragma: no cover
                raise NotImplementedError

        register_judge("dead", _Dead)
        r = self.client.post(
            "/api/pipeline/run/judge",
            json={"judge": {"judge": "dead:m", "limit": 3}},
        )
        self.assertEqual(r.status_code, 200, r.text)
        for _ in range(200):
            job = next(
                x
                for x in self.client.get("/api/pipeline/status").json()["steps"]
                if x["id"] == "judge"
            )["job"]
            if job["state"] != "running":
                break
            _time.sleep(0.05)
        self.assertEqual(job["state"], "failed", job)
        self.assertIn("no turn could be judged", job["message"])
        self.assertIn("check the judge under Settings", job["message"])
        self.assertIn("HTTP 404", job["message"])

    def test_benchmark_payload_names_the_runs_root_and_the_link_step_runs_it(self) -> None:
        # The Benchmark page: with no runs root the page says so; with one,
        # "Link benchmark runs" is the correlate step, run from the page.
        from session_analytics import config as cfgmod
        from session_analytics import pipeline_jobs as pj

        pj._jobs.clear()
        self.addCleanup(pj._jobs.clear)
        with packaged_config({cfgmod.ENV_BENCHMARK_RUNS_ROOT: ""}):
            body = self.client.get("/api/dashboard/benchmark").json()
            self.assertEqual(body["runs_root"], {"path": "", "configured": False, "is_dir": False})
            self.assertEqual(body["link_job"]["state"], "idle")
            steps = {s["id"]: s for s in self.client.get("/api/pipeline/status").json()["steps"]}
            self.assertIn("No runs root configured", steps["correlate"]["blurb"])
            self.assertFalse(steps["correlate"]["done"])
            self.assertIn(cfgmod.ENV_BENCHMARK_RUNS_ROOT, [f["key"] for f in self.client.get("/api/config").json()["fields"]])
            # Skipped by configuration: done, not failed, with the reason.
            self.assertEqual(self.client.post("/api/pipeline/run/correlate", json={}).status_code, 200)
            for _ in range(100):
                if pj.job_state(pj.STEP_CORRELATE)["state"] != "running":
                    break
                _time.sleep(0.02)
            job = pj.job_state(pj.STEP_CORRELATE)
            self.assertEqual((job["state"], job.get("skipped")), ("done", True))

        # A runs root with one record for the fixture session: linked.
        native = self.client.get("/api/sessions").json()["sessions"][0]["session_id"]
        root = Path(tempfile.mkdtemp(prefix="cct-sa-runs-"))
        attempt = root / "run-a" / "task" / "attempt-01"
        attempt.mkdir(parents=True)
        (attempt / C.RUN_RECORD_FILENAME).write_text(json.dumps(
            {"backend_id": "claude-code", "backend": {"metadata": {"session_id": native}}}
        ))
        (attempt / C.SCORE_FILENAME).write_text(json.dumps({
            "schema_version": "1.0", "benchmark_id": "b", "task_id": "t", "backend_id": "claude-code",
            "run_id": "run-a", "attempt": 1, "result": "pass",
            "scores": {"tests_passed": True, "lint_passed": True, "typecheck_passed": True},
            "derived": {"elapsed_seconds": 1.0, "files_changed": 1, "lines_added": 1, "lines_removed": 0},
        }))
        pj._jobs.clear()
        with packaged_config({cfgmod.ENV_BENCHMARK_RUNS_ROOT: str(root)}):
            self.assertEqual(self.client.post("/api/pipeline/run/correlate", json={}).status_code, 200)
            for _ in range(200):
                if pj.job_state(pj.STEP_CORRELATE)["state"] != "running":
                    break
                _time.sleep(0.02)
            job = pj.job_state(pj.STEP_CORRELATE)
            self.assertEqual(job["state"], "done", job)
            self.assertEqual(job["progress"]["linked"], 1)
            self.assertIn("linked 1 sessions", job["message"])
            body = self.client.get("/api/dashboard/benchmark").json()
            self.assertEqual(body["sessions_linked"], 1)
            self.assertTrue(body["runs_root"]["is_dir"])
            steps = {s["id"]: s for s in self.client.get("/api/pipeline/status").json()["steps"]}
            self.assertTrue(steps["correlate"]["done"])
            self.assertIn(str(root), steps["correlate"]["blurb"])

    def test_embed_models_lists_only_models_that_can_embed(self) -> None:
        # Ollama reports a capability per model (/api/show); the Settings
        # dropdown must offer only the ones that embed, or a chat model
        # picked there refuses the whole pass later.
        import io
        import urllib.request

        from session_analytics import config as cfgmod

        tags = {"models": [{"name": "qwen3.6:27b"}, {"name": "nomic-embed-text:latest"}, {"name": "llama3.2:latest"}]}
        caps = {
            "qwen3.6:27b": ["completion", "tools", "thinking"],
            "nomic-embed-text:latest": ["embedding"],
            "llama3.2:latest": ["completion", "tools"],
        }

        class _Resp(io.BytesIO):
            def __enter__(self):
                return self

            def __exit__(self, *a):
                return False

        def fake_urlopen(req, timeout=0):
            url = req if isinstance(req, str) else req.full_url
            if url.endswith("/api/tags"):
                return _Resp(json.dumps(tags).encode())
            if url.endswith("/api/show"):
                model = json.loads(req.data.decode())["model"]
                return _Resp(json.dumps({"capabilities": caps[model]}).encode())
            raise AssertionError(url)

        with packaged_config({cfgmod.ENV_EMBED_BACKEND: "ollama", cfgmod.ENV_EMBED_MODEL: ""}), \
             mock.patch.object(urllib.request, "urlopen", fake_urlopen):
            m = self.client.get("/api/embed/models").json()
        self.assertTrue(m["reachable"])
        self.assertEqual(m["models"], ["nomic-embed-text:latest"])
        self.assertEqual(m["not_embedding"], ["llama3.2:latest", "qwen3.6:27b"])

        # An older Ollama answers /api/show WITHOUT a capabilities field:
        # unknown is not "cannot embed" — every model stays offered.
        for name in caps:
            caps[name] = None

        def fake_urlopen_old(req, timeout=0):
            url = req if isinstance(req, str) else req.full_url
            if url.endswith("/api/tags"):
                return _Resp(json.dumps(tags).encode())
            if url.endswith("/api/show"):
                return _Resp(json.dumps({"modelfile": "FROM x"}).encode())
            raise AssertionError(url)

        with packaged_config({cfgmod.ENV_EMBED_BACKEND: "ollama", cfgmod.ENV_EMBED_MODEL: ""}), \
             mock.patch.object(urllib.request, "urlopen", fake_urlopen_old):
            m = self.client.get("/api/embed/models").json()
        self.assertEqual(m["models"], ["llama3.2:latest", "nomic-embed-text:latest", "qwen3.6:27b"])
        self.assertEqual(m["not_embedding"], [])

    def test_team_alerts_route_and_alerts_in_status(self) -> None:
        from session_analytics import config as cfgmod

        with packaged_config({cfgmod.ENV_BUDGET_TEAM_DAILY: ""}):
            body = self.client.get("/api/team/alerts").json()
        self.assertEqual((body["alerts"], body["breaches"], body["derived"]), ([], 0, True))
        self.assertIsNone(body["budgets"]["team_daily_usd"])
        self.assertIn("alerts", self.client.get("/api/team/status").json())
        # A tiny team budget: the fixture session's cost breaches it —
        # unless nothing is priced, in which case no alert (honesty).
        with packaged_config({cfgmod.ENV_BUDGET_TEAM_MONTHLY: "0.000001"}):
            body = self.client.get("/api/team/alerts").json()
        self.assertEqual(body["budgets"]["team_monthly_usd"], 0.000001)
        status = self.client.get("/api/team/status").json()
        priced = status["totals"]["windows"]["30d"]["cost_usd"]
        if priced:
            self.assertEqual(body["breaches"], 1)
            self.assertEqual(body["alerts"][0]["scope"], "team")
        else:
            self.assertEqual(body["alerts"], [])

    def test_team_status_route(self) -> None:
        r = self.client.get("/api/team/status")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertEqual(body["store"], {"dialect": "sqlite", "shared": False})
        self.assertEqual(body["active_window_seconds"], 300)
        self.assertEqual(body["totals"]["developers"], len(body["developers"]))
        self.assertTrue(all(d["liveness"] in ("active", "idle", "unknown") for d in body["developers"]))
        self.assertEqual(self.client.get("/api/team/status", params={"window": 60}).json()["active_window_seconds"], 60)
        self.assertEqual(self.client.get("/api/team/status", params={"window": 0}).status_code, 400)

    def test_ask_streams_steps_and_the_answer_from_the_settings_judge(self) -> None:
        # Ask: the judge in Settings (and only that one) answers a question
        # by calling read-only tools; the page sees every step as NDJSON.
        from session_analytics import config as cfgmod
        from session_analytics.judge.registry import register_judge

        sid = self.client.get("/api/sessions").json()["sessions"][0]["id"]
        replies = [
            json.dumps({"tool": "session_summary", "args": {"session_id": sid}, "why": "look"}),
            json.dumps({"answer": f"Session #{sid} is the only one.", "sessions": [sid]}),
        ]

        class _Asker:
            judge_id = "asker"

            def __init__(self, model: str = "") -> None:
                self._model = model or "a"

            def rate_turn(self, ctx, rubric):  # pragma: no cover
                raise NotImplementedError

            def complete(self, prompt, *, timeout=120):
                return replies.pop(0)

        register_judge("asker", _Asker)
        absent = str(Path(tempfile.mkdtemp()) / "no-graph")
        with packaged_config({cfgmod.ENV_JUDGE_BACKEND: "asker", cfgmod.ENV_KUZU_PATH: absent,
                              ENV_NOISE_MIN_DURATION: "0"}):
            info = self.client.get("/api/ask").json()
            self.assertEqual(info["judge"]["spec"], "asker:a")
            self.assertEqual(info["facts"]["sessions"], 1)
            self.assertTrue(info["examples"])
            r = self.client.post("/api/ask", json={"question": "what is there?", "history": []})
            self.assertEqual(r.status_code, 200)
            self.assertTrue(r.headers["content-type"].startswith("application/x-ndjson"))
            events = [json.loads(line) for line in r.text.splitlines() if line.strip()]
            self.assertEqual([e["event"] for e in events], ["judge", "step", "result", "answer"])
            self.assertEqual(events[0]["judge"], "asker:a")
            self.assertEqual(events[1]["tool"], "session_summary")
            self.assertEqual(events[2]["session_ids"], [sid])
            self.assertIn('"session_key": "claude-code:', events[2]["result_text"])
            self.assertEqual(events[3]["sessions"], [sid])
            self.assertEqual(events[3]["unverified"], [])
            self.assertEqual(info["facts"]["project_count"], 1)
            self.assertEqual(info["facts"]["graph_state"], "absent")
            r = self.client.post("/api/ask", json={"question": "   "})
            self.assertEqual(r.status_code, 400)

    def test_ask_without_a_judge_base_url_is_an_error_event(self) -> None:
        from session_analytics import config as cfgmod

        with packaged_config({cfgmod.ENV_JUDGE_BACKEND: "openai", cfgmod.ENV_JUDGE_BASE_URL: ""}):
            r = self.client.post("/api/ask", json={"question": "anything"})
            events = [json.loads(line) for line in r.text.splitlines() if line.strip()]
            self.assertEqual(events[-1]["event"], "error")
            self.assertEqual(events[-1]["prerequisite"], "judge")
            self.assertIn("base URL", events[-1]["error"])

    def test_judge_test_reports_the_answer_or_the_backends_own_reason(self) -> None:
        # Settings → "Test judge": one call to the SAVED judge, so a wrong
        # URL or model is seen before a batch, with the backend's reason.
        from session_analytics import config as cfgmod
        from session_analytics.judge.contracts import JudgeTransportError
        from session_analytics.judge.registry import register_judge

        class _Probe:
            judge_id = "probe"
            fail = False

            def __init__(self, model: str = "") -> None:
                self._model = model or "p"

            def rate_turn(self, ctx, rubric):  # pragma: no cover
                raise NotImplementedError

            def complete(self, prompt, *, timeout=120):
                if _Probe.fail:
                    raise JudgeTransportError("HTTP 404: The model `p` does not exist.")
                return '{"ok": true}'

        register_judge("probe", _Probe)
        with packaged_config({cfgmod.ENV_JUDGE_BACKEND: "probe"}):
            r = self.client.post("/api/judge/test").json()
            self.assertTrue(r["ok"], r)
            self.assertEqual((r["judge"], r["answer"]), ("probe:p", '{"ok": true}'))
            _Probe.fail = True
            r = self.client.post("/api/judge/test").json()
            self.assertFalse(r["ok"])
            self.assertIn("HTTP 404", r["error"])

    def test_sessions_sort_params_are_echoed_and_validated(self) -> None:
        r = self.client.get("/api/sessions", params={"sort": "error_count", "order": "asc"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual((r.json()["sort"], r.json()["order"]), ("error_count", "asc"))
        self.assertEqual(self.client.get("/api/sessions", params={"sort": "nope"}).status_code, 400)
        self.assertEqual(self.client.get("/api/sessions", params={"order": "sideways"}).status_code, 400)

    def test_sessions_report_the_total_and_page_through_it(self) -> None:
        # The list is a page; `total` is what the filters match before
        # limit and offset, under the same noise choice as the rows.
        probe_id = self._insert_probe()
        body = self.client.get("/api/sessions").json()
        self.assertEqual((body["total"], body["limit"], body["offset"]), (1, 50, 0))
        shown = {"include_noise": "true", "limit": 1}
        first = self.client.get("/api/sessions", params=shown).json()
        second = self.client.get("/api/sessions", params={**shown, "offset": 1}).json()
        self.assertEqual((first["total"], second["total"]), (2, 2))
        ids = [s["id"] for s in first["sessions"] + second["sessions"]]
        self.assertEqual(len(ids), 2)
        self.assertEqual(len(set(ids)), 2)
        self.assertIn(probe_id, ids)
        past = self.client.get("/api/sessions", params={**shown, "offset": 2}).json()
        self.assertEqual((past["sessions"], past["total"]), ([], 2))
        # a filter narrows the total with the rows
        none = self.client.get("/api/sessions", params={"query": "no-such-project-anywhere"}).json()
        self.assertEqual((none["sessions"], none["total"]), ([], 0))
        self.assertEqual(self.client.get("/api/sessions", params={"offset": -1}).status_code, 400)
        self.assertEqual(self.client.get("/api/sessions", params={"limit": 0}).status_code, 400)

    def test_session_tags_are_set_by_hand_shown_in_the_list_and_sortable(self) -> None:
        sid = self._session_id()
        row = self.client.get("/api/sessions").json()["sessions"][0]
        self.assertEqual(row["tags"], {"favorite": False, "todo": False, "analyzed_kinds": 0, "analysis_kinds_total": 3})
        # cost coverage rides on every row so a priced subtotal is never
        # presented as the whole cost
        cov = row["cost_coverage"]
        self.assertEqual(set(cov), {"priced_turns", "priceable_turns", "complete"})
        self.assertEqual(cov["complete"], cov["priceable_turns"] > 0 and cov["priced_turns"] >= cov["priceable_turns"])
        r = self.client.put(f"/api/sessions/{sid}/tags/favorite", json={"on": True})
        self.assertEqual(r.status_code, 200, r.text)
        self.assertTrue(r.json()["tags"]["favorite"])
        self.assertTrue(self.client.get(f"/api/sessions/{sid}").json()["tags"]["favorite"])
        self.assertEqual(self.client.get("/api/sessions", params={"sort": "favorite"}).status_code, 200)
        self.assertEqual(self.client.get("/api/sessions", params={"sort": "analyzed"}).status_code, 200)
        self.assertFalse(
            self.client.put(f"/api/sessions/{sid}/tags/favorite", json={"on": False}).json()["tags"]["favorite"]
        )
        # derived, not settable; unknown session
        self.assertEqual(self.client.put(f"/api/sessions/{sid}/tags/analyzed", json={"on": True}).status_code, 400)
        self.assertEqual(self.client.put("/api/sessions/99999/tags/todo", json={"on": True}).status_code, 404)
        # analyzed follows a parsed analysis
        self._register_fake_judge(json.dumps({"summary": "ok", "findings": []}))
        self.client.post(f"/api/sessions/{sid}/analysis/tuning", json={"judge": "fake:x"})
        self.assertEqual(self.client.get(f"/api/sessions/{sid}").json()["tags"]["analyzed_kinds"], 1)

    # ── feedback (#371 A3) ────────────────────────────────────────────
    def test_feedback_is_written_by_the_server_s_own_developer_and_read_back(self) -> None:
        from session_analytics.config import ENV_DEVELOPER_ID

        sid = self._session_id()
        with mock.patch.dict("os.environ", {ENV_DEVELOPER_ID: "reviewer-one"}):
            # A body that claims a source is ignored: the server names it.
            r = self.client.post(f"/api/sessions/{sid}/feedback", json={
                "name": C.FEEDBACK_NAME_NOTE, "value": "wrong file", "sequence_num": 1,
                "rationale": "it read app.py",
                "source_id": "someone-else", "source_type": C.FEEDBACK_SOURCE_JUDGE,
            })
        self.assertEqual(r.status_code, 200, r.text)
        row = r.json()
        self.assertEqual((row["source_type"], row["source_id"]), (C.FEEDBACK_SOURCE_HUMAN, "reviewer-one"))
        self.assertEqual((row["name"], row["value"], row["sequence_num"], row["tool_sequence_num"]),
                         (C.FEEDBACK_NAME_NOTE, "wrong file", 1, None))
        # The session's own developer_id is not the source either.
        self.assertNotEqual(row["source_id"], self.client.get(f"/api/sessions/{sid}").json()["developer_id"])
        # A tool-call row, a session row, then a replacement of the first.
        call = self.client.post(f"/api/sessions/{sid}/feedback", json={
            "name": C.LABEL_BOOL_NAMES[0], "value": True, "sequence_num": 1, "tool_sequence_num": 0,
        }).json()
        rating = self.client.post(f"/api/sessions/{sid}/feedback",
                                  json={"name": C.FEEDBACK_NAME_RATING, "value": 4}).json()
        again = self.client.post(f"/api/sessions/{sid}/feedback", json={
            "name": C.FEEDBACK_NAME_NOTE, "value": "wrong file, then fixed", "sequence_num": 1,
            "supersedes": row["id"],
        }).json()
        detail = self.client.get(f"/api/sessions/{sid}").json()
        self.assertEqual([f["id"] for f in detail["feedback"]], [rating["id"]])
        turn1 = next(t for t in detail["turns"] if t["sequence_num"] == 1)
        self.assertEqual([f["id"] for f in turn1["feedback"]], [again["id"]])
        self.assertEqual([f["id"] for f in turn1["tool_calls"][0]["feedback"]], [call["id"]])
        listed = self.client.get(f"/api/sessions/{sid}/feedback").json()["feedback"]
        self.assertEqual([f["id"] for f in listed], [again["id"], rating["id"], call["id"], row["id"]])
        self.assertEqual(listed[-1]["superseded_by"], again["id"])

    def test_feedback_vocabulary_is_the_server_s_one_list(self) -> None:
        names = self.client.get("/api/feedback/vocabulary").json()["names"]
        self.assertEqual([n["name"] for n in names], [n for n, _ in C.FEEDBACK_VOCABULARY])
        rating = next(n for n in names if n["name"] == C.FEEDBACK_NAME_RATING)
        self.assertEqual((rating["type"], rating["min"], rating["max"]),
                         (C.FEEDBACK_TYPE_NUM, C.FEEDBACK_RATING_MIN, C.FEEDBACK_RATING_MAX))
        self.assertEqual(names[0], {"name": C.LABEL_BOOL_NAMES[0], "type": C.FEEDBACK_TYPE_BOOL})

    def test_feedback_refusals_are_404_for_targets_and_400_for_the_rules(self) -> None:
        sid = self._session_id()
        post = lambda body, s=sid: self.client.post(f"/api/sessions/{s}/feedback", json=body)  # noqa: E731
        self.assertEqual(post({"name": "n", "value": True}, 99999).status_code, 404)
        self.assertEqual(post({"name": "n", "value": True, "sequence_num": 999}).status_code, 404)
        self.assertEqual(post({"name": "n", "value": True, "sequence_num": 1, "tool_sequence_num": 9}).status_code, 404)
        self.assertEqual(self.client.get("/api/sessions/99999/feedback").status_code, 404)
        self.assertEqual(post({"name": C.FEEDBACK_NAME_RATING, "value": 9}).status_code, 400)
        self.assertEqual(post({"name": C.LABEL_BOOL_NAMES[0], "value": "yes"}).status_code, 400)
        self.assertEqual(post({"name": "", "value": True}).status_code, 400)
        self.assertEqual(post({"name": "n", "value": [1]}).status_code, 400)
        self.assertEqual(post({"name": "n"}).status_code, 422)
        base = post({"name": "n", "value": "a", "sequence_num": 1}).json()
        self.assertEqual(post({"name": "m", "value": "b", "sequence_num": 1, "supersedes": base["id"]}).status_code, 400)
        self.assertEqual(post({"name": "n", "value": "b", "supersedes": base["id"]}).status_code, 400)
        self.assertEqual(post({"name": "n", "value": "b", "sequence_num": 1, "supersedes": base["id"]}).status_code, 200)
        self.assertEqual(post({"name": "n", "value": "c", "sequence_num": 1, "supersedes": base["id"]}).status_code, 400)

    def test_embedding_endpoints_and_the_similar_steps_in_the_pipeline(self) -> None:
        # Settings → Embeddings: the configured embedding, its model list,
        # a probe; the pipeline knows embed + similar and their counts.
        from session_analytics.embedding.contracts import EmbeddingResult
        from session_analytics.embedding.registry import register_embedding

        class _Fake:
            def __init__(self, model="", *, base_url=""):
                self.model = model

            def probe(self):
                if self.model == "broken":
                    raise RuntimeError("model 'broken' not found")

            def embed(self, text):
                if self.model == "dead":
                    raise RuntimeError("connection refused")
                return EmbeddingResult(vector=(0.1, 0.2, 0.3), resolved_model=self.model or "fake-default")

        register_embedding("fake", _Fake)
        from session_analytics import config as cfgmod

        with mock.patch.dict("os.environ", {cfgmod.ENV_EMBED_BACKEND: "fake", cfgmod.ENV_EMBED_MODEL: "tiny"}):
            m = self.client.get("/api/embed/models").json()
            self.assertEqual(m["configured"], {"backend": "fake", "model": "tiny", "spec": "fake:tiny", "model_set": True})
            t = self.client.post("/api/embed/test").json()
            self.assertTrue(t["ok"], t)
            self.assertEqual((t["dimensions"], t["model"]), (3, "tiny"))
        with mock.patch.dict("os.environ", {cfgmod.ENV_EMBED_BACKEND: "fake", cfgmod.ENV_EMBED_MODEL: "broken"}):
            t = self.client.post("/api/embed/test").json()
            self.assertFalse(t["ok"])
            self.assertIn("not found", t["error"])
        st = self.client.get("/api/pipeline/status").json()
        self.assertEqual([s["id"] for s in st["steps"]], ["ingest", "correlate", "graph", "embed", "similar", "judge", "kpis"])
        self.assertIn("embedded", st["counts"])
        self.assertIn("similar_edges", st["counts"])
        # no embedding model → the embed step fails at once with the fix
        with mock.patch.dict("os.environ", {cfgmod.ENV_EMBED_BACKEND: "fake", cfgmod.ENV_EMBED_MODEL: ""}):
            self.assertEqual(self.client.post("/api/pipeline/run/embed").status_code, 200)
            import time as _t

            for _ in range(100):
                job = next(x for x in self.client.get("/api/pipeline/status").json()["steps"] if x["id"] == "embed")["job"]
                if job["state"] != "running":
                    break
                _t.sleep(0.05)
            self.assertEqual(job["state"], "failed")
            self.assertIn("Settings → Embeddings", job["message"])
        self.assertEqual(self.client.post("/api/pipeline/run-all", json={"steps": ["nope"]}).status_code, 400)
        # a pass in which every embedding failed is a FAILED step that
        # keeps the reason — not "done: embedded 0 of 1; 1 failed"
        with mock.patch.dict("os.environ", {cfgmod.ENV_EMBED_BACKEND: "fake", cfgmod.ENV_EMBED_MODEL: "dead"}):
            self.assertEqual(self.client.post("/api/pipeline/run/embed").status_code, 200)
            for _ in range(100):
                job = next(x for x in self.client.get("/api/pipeline/status").json()["steps"] if x["id"] == "embed")["job"]
                if job["state"] != "running":
                    break
                _t.sleep(0.05)
            self.assertEqual(job["state"], "failed", job)
            self.assertIn("connection refused", job["message"])
            self.assertIn("Settings → Embeddings", job["message"])

    def test_get_config(self) -> None:
        from session_analytics import config as cfgmod

        with packaged_config({cfgmod.ENV_JUDGE_BACKEND: "", cfgmod.ENV_JUDGE_MODEL: ""}):
            r = self.client.get("/api/config")
        self.assertEqual(r.status_code, 200)
        body = r.json()
        self.assertIn("configured", body)
        keys = {f["key"] for f in body["fields"]}
        self.assertIn("CCT_SA_DB", keys)
        self.assertIn("CCT_SA_JUDGE_API_KEY", keys)
        # The API-key field is secret → its value is never sent to the browser.
        apikey = next(f for f in body["fields"] if f["key"] == "CCT_SA_JUDGE_API_KEY")
        self.assertTrue(apikey["secret"])
        self.assertEqual(apikey["value"], "")
        # Privacy AC: the packaged default judge is local-only Ollama.
        self.assertTrue(body["judge_default"].startswith("ollama"))
        self.assertIn("openai", body["judge_backends"])

    def test_put_config_drops_blank_secret(self) -> None:
        from unittest import mock

        captured = {}
        with mock.patch("session_analytics.config.write_env_file",
                        side_effect=lambda v, *a, **k: captured.update(v)):
            r = self.client.put("/api/config", json={"values": {
                "CCT_SA_DB": "sqlite:////tmp/y.db",
                "CCT_SA_JUDGE_API_KEY": "",      # blank secret = unchanged → dropped
            }})
        self.assertEqual(r.status_code, 200)
        self.assertTrue(r.json()["ok"])
        self.assertIn("CCT_SA_DB", captured)
        self.assertNotIn("CCT_SA_JUDGE_API_KEY", captured)  # not overwritten with blank


@unittest.skipUnless(_FASTAPI, "fastapi/httpx not installed; API tests skipped (covered in CI)")
class TestStudioStartupConfig(RegistryResetTestCase):
    def test_an_explicit_dsn_replaces_a_stale_saved_store_at_startup(self) -> None:
        # serve --db NEW validates NEW; the Studio's own startup check must
        # validate the same effective store, not reload an old saved DSN.
        import os
        import shutil

        from session_analytics import config as cfgmod
        from session_analytics.api.server import create_app

        tmp = Path(tempfile.mkdtemp(prefix="cct-sa-start-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        old = tmp / ".code-copilot-team" / "session-analytics.db"
        old.parent.mkdir()
        old.write_text("store")
        new = f"sqlite:///{tmp / 'new.db'}"
        env = dict(os.environ)
        env["HOME"] = env["USERPROFILE"] = str(tmp)
        for k in ("CCT_HOME", "CCT_SA_DB", "CCT_SA_DSN", "CCT_SA_KUZU_PATH"):
            env.pop(k, None)
        saved = {cfgmod.ENV_DB: f"sqlite:///{old}"}
        with mock.patch.dict(os.environ, env, clear=True), \
             mock.patch.object(cfgmod, "_USER_CONFIG", tmp / "none.json"), \
             mock.patch.object(cfgmod, "parse_env_file", lambda *a, **k: saved):
            self.assertEqual(cfgmod.load_config(dsn=new).dsn, new)
            app = create_app(new)
            from fastapi.testclient import TestClient

            client = TestClient(app, base_url="http://127.0.0.1:8765")
            for path in (
                "/api/config", "/api/settings", "/api/dashboard/kpis",
                "/api/dashboard/latency", "/api/dashboard/benchmark", "/api/pipeline/status",
            ):
                with self.subTest(path=path):
                    r = client.get(path)
                    self.assertEqual(r.status_code, 200, (path, r.text[:200]))
            body = client.get("/api/config").json()
            self.assertEqual(body["effective_dsn"], new)
            self.assertTrue(body["dsn_overridden"])
            with mock.patch("session_analytics.api.db_test.probe",
                            return_value={"ok": True}) as pr:
                r = client.post("/api/settings/test-connection", json={})
            self.assertEqual(r.status_code, 200)
            self.assertIn(f"sqlite:///{old}", pr.call_args.kwargs["configured_dsns"])
        self.assertEqual(app.title, "session-analytics Studio API")

    def test_test_connection_refuses_a_saved_dsn_in_the_old_home(self) -> None:
        import os
        import shutil
        import sqlite3

        from session_analytics import config as cfgmod
        from session_analytics.api.server import create_app
        from fastapi.testclient import TestClient

        tmp = Path(tempfile.mkdtemp(prefix="cct-sa-start-"))
        self.addCleanup(shutil.rmtree, tmp, True)
        old = tmp / ".code-copilot-team" / "session-analytics.db"
        old.parent.mkdir()
        conn = sqlite3.connect(old)
        conn.execute("CREATE TABLE copilot_session (id INTEGER PRIMARY KEY)")
        conn.execute("CREATE TABLE schema_version (version INTEGER)")
        conn.commit()
        conn.close()
        before = old.read_bytes()
        new = f"sqlite:///{tmp / 'new.db'}"
        env = dict(os.environ)
        env["HOME"] = env["USERPROFILE"] = str(tmp)
        for k in ("CCT_HOME", "CCT_SA_DB", "CCT_SA_DSN", "CCT_SA_KUZU_PATH"):
            env.pop(k, None)
        saved = {cfgmod.ENV_DB: f"sqlite:///{old}"}
        with mock.patch.dict(os.environ, env, clear=True), \
             mock.patch.object(cfgmod, "_USER_CONFIG", tmp / "none.json"), \
             mock.patch.object(cfgmod, "parse_env_file", lambda *a, **k: saved):
            app = create_app(new)
            client = TestClient(app, base_url="http://127.0.0.1:8765")
            r = client.post("/api/settings/test-connection", json={"dsn": f"sqlite:///{old}"})
            self.assertEqual(r.status_code, 200)
            body = r.json()
            self.assertFalse(body["ok"])
            self.assertEqual(body["error_code"], C.PROBE_ERR_LEGACY_HOME)
            self.assertEqual(body["error"], C.PROBE_ERROR_MESSAGES[C.PROBE_ERR_LEGACY_HOME])
            self.assertEqual(client.get("/api/config").json()["effective_dsn"], new)
        self.assertEqual(old.read_bytes(), before)


if __name__ == "__main__":
    unittest.main()


@unittest.skipUnless(_FASTAPI, "fastapi/httpx not installed; API tests skipped (covered in CI)")
class TestRoutingEvidenceApi(RegistryResetTestCase):
    """routing-shadow T3: the routing evidence endpoints over HTTP —
    evidence, recommendations, empty, invalid, and evidence-file
    states, with the no-path boundary held at the HTTP layer."""

    def setUp(self) -> None:
        super().setUp()
        import tempfile
        from pathlib import Path
        from unittest import mock

        from session_analytics._register import register_all
        register_all()
        self.base = Path(tempfile.mkdtemp(prefix="SENSITIVE-API-ROOT."))
        self.addCleanup(__import__("shutil").rmtree, self.base,
                        ignore_errors=True)
        from session_analytics.tests.test_routing_evidence import (
            TestEvidenceLoading,
        )

        self.published = TestEvidenceLoading._publish_fixture(self, self.base)
        self._env = mock.patch.dict(
            "os.environ",
            {"CCT_SA_ROUTING_EVIDENCE_ROOTS": str(self.base / "out")},
        )
        self._env.start()
        self.addCleanup(self._env.stop)
        from fastapi.testclient import TestClient

        from session_analytics.api.server import create_app

        self.client = TestClient(create_app(self.sqlite_dsn()),
                                 base_url="http://127.0.0.1:8765")

    def test_settings_expose_only_the_sanitized_shape(self) -> None:
        r = self.client.get("/api/settings")
        self.assertEqual(r.status_code, 200)
        shape = r.json()["routing_evidence"]
        self.assertEqual(shape, {"configured": True, "root_count": 1})
        self.assertNotIn("SENSITIVE-API-ROOT", r.text)

    def test_evidence_and_recommendation_flow(self) -> None:
        r = self.client.get("/api/routing/evidence")
        self.assertEqual(r.status_code, 200)
        (entry,) = r.json()["sets"]
        self.assertEqual(entry["state"], "valid")
        set_id = entry["set_id"]
        self.assertEqual(set_id, self.published.set_id)
        self.assertNotIn("SENSITIVE-API-ROOT", r.text)

        detail = self.client.get(f"/api/routing/evidence/{set_id}")
        self.assertEqual(detail.status_code, 200)
        self.assertEqual(detail.json()["report"]["schema_version"], 1)
        self.assertNotIn("SENSITIVE-API-ROOT", detail.text)

        recs = self.client.get(
            f"/api/routing/evidence/{set_id}/recommendations")
        self.assertEqual(recs.status_code, 200)
        for rec in recs.json()["recommendations"]:
            self.assertEqual(rec["evidence_set_id"], set_id)
        self.assertNotIn("SENSITIVE-API-ROOT", recs.text)

        refs = sorted(
            json.loads(
                (self.published.path / "manifest.json").read_text(
                    encoding="utf-8")
            )["evidence_files"]
        )
        served = self.client.get(
            f"/api/routing/evidence/{set_id}/evidence-file",
            params={"ref": refs[0]},
        )
        self.assertEqual(served.status_code, 200)
        self.assertNotIn("SENSITIVE-API-ROOT", served.text)
        refused = self.client.get(
            f"/api/routing/evidence/{set_id}/evidence-file",
            params={"ref": "../outside"},
        )
        self.assertEqual(refused.status_code, 404)
        self.assertEqual(refused.json()["detail"], "unknown_reference")

    def test_artifact_surface_over_http(self) -> None:
        # T4 round-2: locators are followable — each validated artifact
        # serves verbatim through the closed read-only surface
        set_id = self.published.set_id
        for artifact in ("report", "routing_runs", "outcome_matrix"):
            r = self.client.get(
                f"/api/routing/evidence/{set_id}/artifact/{artifact}")
            self.assertEqual(r.status_code, 200)
            body = r.json()
            self.assertEqual(body["artifact"], artifact)
            self.assertEqual(body["set_id"], set_id)
            self.assertNotIn("SENSITIVE-API-ROOT", r.text)
        records = self.client.get(
            f"/api/routing/evidence/{set_id}/artifact/routing_runs"
        ).json()["content"]["records"]
        self.assertTrue(records and records[0]["routing_decisions"])
        refused = self.client.get(
            f"/api/routing/evidence/{set_id}/artifact/manifest")
        self.assertEqual(refused.status_code, 404)
        self.assertEqual(refused.json()["detail"], "unknown_reference")

    def test_unknown_set_and_empty_root_states(self) -> None:
        r = self.client.get("/api/routing/evidence/" + "0" * 64)
        self.assertEqual(r.status_code, 404)
        self.assertNotIn("SENSITIVE-API-ROOT", r.text)
        import os
        from unittest import mock as _mock

        with _mock.patch.dict(os.environ,
                              {"CCT_SA_ROUTING_EVIDENCE_ROOTS":
                               str(self.base / "does-not-exist")}):
            empty = self.client.get("/api/routing/evidence")
            self.assertEqual(empty.status_code, 200)
            self.assertEqual(empty.json()["sets"], [])

    def test_invalid_set_surfaces_over_http(self) -> None:
        report = self.published.path / "report.json"
        report.write_text("{not json", encoding="utf-8")
        r = self.client.get("/api/routing/evidence")
        self.assertEqual(r.status_code, 200)
        (entry,) = r.json()["sets"]
        self.assertEqual(entry["state"], "invalid_evidence")
        self.assertNotIn("SENSITIVE-API-ROOT", r.text)

    # ── routing-calibration (#266) T4: the three decision-10 routes ──
    def test_calibration_endpoints_over_http(self) -> None:
        import os
        from unittest import mock as _mock

        # Point BOTH calibration paths at identifiable locations: the
        # sweep below proves neither reaches a payload.
        with _mock.patch.dict(os.environ, {
            "CCT_SA_CALIBRATION_ROOT": str(self.base / "SENSITIVE-CALIB"),
            "CCT_SA_CALIBRATION_POLICY_SOURCE":
                str(self.base / "SENSITIVE-POLICY.toml"),
        }):
            gates = self.client.get("/api/routing/calibration")
            self.assertEqual(gates.status_code, 200)
            body = gates.json()
            self.assertEqual(body["state"], "report")
            self.assertEqual(
                sorted(g["id"] for g in body["report"]["gates"]),
                sorted(GATE_IDS))
            self.assertFalse(body["report"]["calibrated"])
            # agreement rides beside the verdicts in every state
            self.assertIn("agreement", body["evaluation"])
            self.assertFalse(body["evaluation"]["present"])
            self.assertNotIn("SENSITIVE", gates.text)

            evaluation = self.client.get(
                "/api/routing/calibration/evaluation")
            self.assertEqual(evaluation.status_code, 200)
            self.assertEqual(evaluation.json()["state"], "insufficient_data")
            self.assertNotIn("SENSITIVE", evaluation.text)

            knn = self.client.get(
                f"/api/routing/evidence/{self.published.set_id}/knn")
            self.assertEqual(knn.status_code, 200)
            self.assertEqual(knn.json()["set_id"], self.published.set_id)
            self.assertNotIn("SENSITIVE", knn.text)

            # an unknown set is a 404, never an empty recommendation list
            unknown = self.client.get(
                "/api/routing/evidence/" + "0" * 64 + "/knn")
            self.assertEqual(unknown.status_code, 404)

    def test_knn_route_uses_one_corpus_snapshot(self) -> None:
        # T4 review P2: the existence check and the derivation must read
        # ONE snapshot, or a set can pass the 404 check and still come
        # back empty. Counting loads proves it structurally.
        import os
        from unittest import mock as _mock

        from session_analytics import routing_evidence

        real = routing_evidence.load_evidence_sets
        calls = []

        def counting(roots):
            calls.append(tuple(roots))
            return real(roots)

        with _mock.patch.dict(os.environ, {
            "CCT_SA_CALIBRATION_POLICY_SOURCE": "",
        }), _mock.patch.object(routing_evidence, "load_evidence_sets",
                               counting):
            r = self.client.get(
                f"/api/routing/evidence/{self.published.set_id}/knn")
        self.assertEqual(r.status_code, 200)
        self.assertEqual(len(calls), 1, calls)
