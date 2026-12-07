# Tests for Studio's LLM catalog (#400 FR-26, D14; slice S9, #567): the
# view, the explained launch and the edit, all through the cct command line
# against the shipped example catalog in a throwaway home.
from __future__ import annotations

import hashlib
import importlib.util
import json
import os
import re
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from session_analytics import llm_catalog
from session_analytics.tests.support import RegistryResetTestCase

EXAMPLE = Path(__file__).resolve().parents[3] / "shared/templates/llm/llms.toml.example"
PLANTED = "planted-credential-value-do-not-show"

_FASTAPI = (
    importlib.util.find_spec("fastapi") is not None
    and importlib.util.find_spec("httpx") is not None
)


class _CatalogHome(unittest.TestCase):
    """A throwaway home whose CCT home holds the example catalog."""

    def setUp(self) -> None:
        super().setUp()
        tmp = tempfile.TemporaryDirectory(prefix="cct-llm-studio.")
        self.addCleanup(tmp.cleanup)
        self.home = Path(tmp.name)
        self.catalog = self.home / ".cct" / "llms.toml"
        self.catalog.parent.mkdir()
        self.catalog.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
        env = {"HOME": str(self.home), "DEEPSEEK_API_KEY": PLANTED, "OPENAI_API_KEY": PLANTED}
        patcher = mock.patch.dict(os.environ, env)
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("CCT_HOME", None)


class TestCatalogView(_CatalogHome):
    def test_the_view_lists_targets_fields_and_the_hash_from_the_cli(self) -> None:
        view = llm_catalog.catalog_view()
        self.assertTrue(view["exists"], view["error"])
        self.assertIsNone(view["error"])
        self.assertTrue(view["valid"])
        self.assertEqual(view["catalog"], "~/.cct/llms.toml")
        self.assertRegex(view["sha256"], r"^[0-9a-f]{64}$")
        paths = {f["path"] for f in view["fields"]}
        self.assertIn("llms.deepseek.model", paths)
        self.assertIn("bindings.deepseek-claude.max_output_tokens", paths)
        self.assertFalse([p for p in paths if re.search(r"endpoint|credential|base_url|kind|harness|\.llm$", p)])
        self.assertIn("deepseek", {t["target"] for t in view["targets"]})
        self.assertTrue(view["compatibility"])

    def test_no_value_of_a_credential_and_no_home_path_leaves_the_server(self) -> None:
        blob = json.dumps(llm_catalog.catalog_view())
        self.assertNotIn(PLANTED, blob)
        self.assertNotIn(str(self.home), blob)

    def test_no_catalog_is_a_normal_state(self) -> None:
        self.catalog.unlink()
        view = llm_catalog.catalog_view()
        self.assertFalse(view["exists"])
        self.assertEqual(view["error"], "no LLM catalog")
        self.assertEqual(view["targets"], [])


class TestCatalogEdit(_CatalogHome):
    def _sha(self) -> str:
        return hashlib.sha256(self.catalog.read_bytes()).hexdigest()

    def test_an_edit_changes_the_field_in_place_and_keeps_the_comments(self) -> None:
        before = self.catalog.read_text(encoding="utf-8")
        sha = self._sha()
        rc, doc = llm_catalog.edit(sha, [{"path": "llms.deepseek.model", "value": "deepseek-v4"}])
        self.assertEqual(rc, 0, doc)
        after = self.catalog.read_text(encoding="utf-8")
        self.assertIn('model = "deepseek-v4"', after)
        changed = [(a, b) for a, b in zip(before.splitlines(), after.splitlines()) if a != b]
        self.assertEqual(changed, [('model = "deepseek-chat"', 'model = "deepseek-v4"')])
        self.assertEqual(doc["edited"], [{"path": "llms.deepseek.model", "value": "deepseek-v4"}])
        self.assertNotEqual(doc["sha256"], sha)

    def test_an_edit_names_the_targets_it_changes(self) -> None:
        # A model is part of the launch identity, so the target's test no
        # longer applies; a display name changes no launch (S9 review).
        rc, doc = llm_catalog.edit(self._sha(), [{"path": "llms.deepseek.model", "value": "deepseek-v4"}])
        self.assertEqual(rc, 0, doc)
        self.assertEqual(doc["affected"], [{"target": "deepseek", "harness": "claude-code", "changed": ["launch_identity"]}])
        rc, doc = llm_catalog.edit(self._sha(), [{"path": "providers.deepseek.display_name", "value": "DeepSeek AI"}])
        self.assertEqual(rc, 0, doc)
        self.assertEqual(doc["affected"], [])

    def test_an_edit_against_a_stale_hash_is_refused(self) -> None:
        sha = self._sha()
        self.catalog.write_text(self.catalog.read_text(encoding="utf-8") + "# changed elsewhere\n", encoding="utf-8")
        rc, doc = llm_catalog.edit(sha, [{"path": "llms.deepseek.model", "value": "x"}])
        self.assertEqual(rc, 3)
        self.assertIn("changed since it was read", doc["error"])
        self.assertNotIn('model = "x"', self.catalog.read_text(encoding="utf-8"))

    def test_fields_that_decide_where_a_request_goes_are_refused(self) -> None:
        sha = self._sha()
        with self.assertRaises(ValueError):
            llm_catalog.edit(sha, [{"path": "endpoints.deepseek.base_url", "value": "https://elsewhere.example"}])
        rc, doc = llm_catalog.edit(sha, [{"path": "bindings.deepseek-claude.endpoint", "value": "ollama"}])
        self.assertEqual(rc, 2)
        self.assertIn("is not a field cct llm edit changes", doc["error"])

    def test_an_edit_that_leaves_a_violation_writes_nothing(self) -> None:
        before = self.catalog.read_text(encoding="utf-8")
        sha = self._sha()
        rc, doc = llm_catalog.edit(sha, [{"path": "bindings.deepseek-claude.max_output_tokens", "value": "0"}])
        self.assertEqual(rc, 1)
        self.assertTrue(doc["violations"])
        self.assertEqual(self.catalog.read_text(encoding="utf-8"), before)

    def test_values_are_checked_before_the_cli_runs(self) -> None:
        sha = self._sha()
        for bad in ("two\nlines", "x" * 201):
            with self.assertRaises(ValueError):
                llm_catalog.edit(sha, [{"path": "llms.deepseek.model", "value": bad}])
        with self.assertRaises(ValueError):
            llm_catalog.edit("not-a-hash", [{"path": "llms.deepseek.model", "value": "x"}])


class TestExplain(_CatalogHome):
    def test_explain_names_the_launch_outside_any_project(self) -> None:
        doc = llm_catalog.explain("codex", "gpt-coder")
        self.assertEqual(doc["command"], "explain")
        self.assertEqual(doc["executable"], "codex")
        self.assertNotIn(PLANTED, json.dumps(doc))

    def test_explain_checks_its_arguments_before_the_cli_runs(self) -> None:
        for harness, target in (("vim", "deepseek"), ("codex", "a b"), ("codex", "--json"), ("codex", "x;y")):
            with self.assertRaises(ValueError):
                llm_catalog.explain(harness, target)


@unittest.skipUnless(_FASTAPI, "fastapi/httpx not installed; API tests skipped (covered in CI)")
class TestLlmCatalogRoutes(RegistryResetTestCase):
    def setUp(self) -> None:
        super().setUp()
        tmp = tempfile.TemporaryDirectory(prefix="cct-llm-studio-api.")
        self.addCleanup(tmp.cleanup)
        home = Path(tmp.name)
        self.catalog = home / ".cct" / "llms.toml"
        self.catalog.parent.mkdir()
        self.catalog.write_text(EXAMPLE.read_text(encoding="utf-8"), encoding="utf-8")
        patcher = mock.patch.dict(os.environ, {"HOME": str(home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop("CCT_HOME", None)
        from fastapi.testclient import TestClient
        from session_analytics.api.server import create_app

        self.client = TestClient(create_app(self.sqlite_dsn()), base_url="http://127.0.0.1:8765")

    def test_the_catalog_route_and_an_edit_through_it(self) -> None:
        r = self.client.get("/api/llm/catalog")
        self.assertEqual(r.status_code, 200)
        sha = r.json()["sha256"]
        ok = self.client.post("/api/llm/edit", json={"sha256": sha, "edits": [{"path": "llms.qwen.model", "value": "qwen3:32b"}]})
        self.assertEqual(ok.status_code, 200, ok.text)
        stale = self.client.post("/api/llm/edit", json={"sha256": sha, "edits": [{"path": "llms.qwen.model", "value": "x"}]})
        self.assertEqual(stale.status_code, 409)
        fresh = ok.json()["sha256"]
        refused = self.client.post(
            "/api/llm/edit", json={"sha256": fresh, "edits": [{"path": "bindings.qwen-claude.max_output_tokens", "value": "0"}]}
        )
        self.assertEqual(refused.status_code, 422)
        bad = self.client.post("/api/llm/edit", json={"sha256": fresh, "edits": [{"path": "endpoints.ollama.base_url", "value": "x"}]})
        self.assertEqual(bad.status_code, 400)

    def test_the_explain_route_checks_its_arguments(self) -> None:
        self.assertEqual(self.client.get("/api/llm/explain", params={"harness": "vim", "target": "qwen"}).status_code, 400)
        r = self.client.get("/api/llm/explain", params={"harness": "claude-code", "target": "qwen"})
        self.assertEqual(r.status_code, 200)
        self.assertEqual(r.json()["identity"]["llm"], "qwen")


if __name__ == "__main__":
    unittest.main()
