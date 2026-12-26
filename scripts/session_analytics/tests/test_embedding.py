# Tests for #285 T1 — embedding contract, registry, config, envelope
# validation. No composer, no runner, no wire code: those are T2–T4.
#
# The FR-9 validation tests are DISCRIMINATORS, one per refusal reason:
# each asserts on the reason text, so a validator collapsed into a
# single "shape is wrong" check fails here rather than passing by
# accident of a neighbouring rule.

from __future__ import annotations

import json
import math
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import session_analytics.tests  # noqa: F401 - the suite's own home
from session_analytics import config as cfgmod
from session_analytics.embedding import _register, ollama_embed
from session_analytics.embedding.contracts import (
    ENVELOPE_SCHEMA_VERSION,
    EmbeddingBackend,
    EmbeddingResult,
    build_envelope,
    validate_envelope,
)
from session_analytics.embedding.registry import (
    UnknownEmbeddingError,
    _reset_for_tests,
    get_embedding,
    list_embedding_ids,
    register_embedding,
)


def _valid_envelope(**overrides):
    env = build_envelope(
        EmbeddingResult(vector=(0.1, -0.2, 0.3), resolved_model="nomic-embed-text"),
        provider="ollama",
        embedded_at="2026-09-02T18:00:00+00:00",
    )
    env.update(overrides)
    return env


class TestEnvelopeValidation(unittest.TestCase):
    def test_valid_nonzero_vector_accepted(self) -> None:
        self.assertIsNone(validate_envelope(_valid_envelope()))

    def test_build_envelope_is_valid_by_construction(self) -> None:
        env = _valid_envelope()
        self.assertEqual(env["schema_version"], ENVELOPE_SCHEMA_VERSION)
        self.assertEqual(env["dim"], 3)

    # ── each FR-9 refusal, for its OWN reason ────────────────────────
    def test_empty_vector_refused(self) -> None:
        err = validate_envelope(_valid_envelope(vector=[], dim=3))
        self.assertIn("empty vector", err)

    def test_zero_vector_refused(self) -> None:
        err = validate_envelope(_valid_envelope(vector=[0.0, 0.0, 0.0]))
        self.assertIn("zero vector", err)

    def test_nan_refused(self) -> None:
        err = validate_envelope(_valid_envelope(vector=[0.1, math.nan, 0.3]))
        self.assertIn("not finite", err)

    def test_inf_refused(self) -> None:
        err = validate_envelope(_valid_envelope(vector=[0.1, math.inf, 0.3]))
        self.assertIn("not finite", err)

    def test_boolean_element_refused(self) -> None:
        # bool is an int subclass — must be refused BEFORE the numeric
        # checks accept it.
        err = validate_envelope(_valid_envelope(vector=[0.1, True, 0.3]))
        self.assertIn("boolean", err)

    def test_dim_mismatch_refused(self) -> None:
        err = validate_envelope(_valid_envelope(dim=7))
        self.assertIn("does not match vector length", err)

    def test_nonpositive_dim_refused(self) -> None:
        err = validate_envelope(_valid_envelope(dim=0, vector=[0.1]))
        self.assertIn("not a positive integer", err)

    def test_boolean_dim_refused(self) -> None:
        err = validate_envelope(_valid_envelope(dim=True, vector=[0.1]))
        self.assertIn("not a positive integer", err)

    def test_empty_model_refused(self) -> None:
        err = validate_envelope(_valid_envelope(model=""))
        self.assertIn("model is empty", err)
        self.assertIn("unattributed", err)  # the reason names the rule

    def test_empty_provider_refused(self) -> None:
        err = validate_envelope(_valid_envelope(provider=""))
        self.assertIn("provider is empty", err)

    def test_wrong_schema_version_refused(self) -> None:
        err = validate_envelope(_valid_envelope(schema_version=2))
        self.assertIn("schema_version", err)
        self.assertIn("refused", err)  # unknown version never best-effort

    def test_missing_schema_version_refused(self) -> None:
        env = _valid_envelope()
        del env["schema_version"]
        self.assertIn("missing fields", validate_envelope(env))

    def test_bad_timestamp_refused(self) -> None:
        err = validate_envelope(_valid_envelope(embedded_at="yesterday-ish"))
        self.assertIn("ISO-8601", err)

    def test_refusal_reasons_are_pairwise_distinct(self) -> None:
        # Four different lies, four different reasons — a collapsed
        # validator cannot satisfy this.
        reasons = {
            validate_envelope(_valid_envelope(vector=[], dim=3)),
            validate_envelope(_valid_envelope(vector=[0.0, 0.0, 0.0])),
            validate_envelope(_valid_envelope(model="")),
            validate_envelope(_valid_envelope(dim=7)),
        }
        self.assertEqual(len(reasons), 4)


class TestRegistry(unittest.TestCase):
    def setUp(self) -> None:
        _reset_for_tests()
        self.addCleanup(_reset_for_tests)

    def test_register_all_resolves_ollama(self) -> None:
        _register.register_all_embeddings()
        self.assertEqual(list_embedding_ids(), ["ollama"])
        backend = get_embedding("ollama", "some-model")
        self.assertIsInstance(backend, EmbeddingBackend)

    def test_duplicate_registration_refused(self) -> None:
        _register.register_all_embeddings()
        with self.assertRaises(RuntimeError):
            register_embedding("ollama", ollama_embed.factory)

    def test_unknown_family_names_the_known_set(self) -> None:
        _register.register_all_embeddings()
        with self.assertRaises(UnknownEmbeddingError) as ctx:
            get_embedding("no-such-backend")
        self.assertIn("ollama", str(ctx.exception))


class _ShimOllama(ollama_embed.OllamaEmbedding):
    """The T3 test transport: canned responses, every call counted.

    Response strings are copied from the RECORDED capture
    (verification-ollama-embed.md), not invented — the whole point of
    T3's sequencing is that the parser and its tests share one source.
    """

    def __init__(self, model="cfg-model", responses=()):
        super().__init__(model=model, base_url="http://shim.invalid")
        self.calls: list[dict] = []
        self._responses = list(responses)

    def _post(self, path, payload):
        self.calls.append({"path": path, "payload": payload})
        if not self._responses:
            raise AssertionError("shim exhausted")
        nxt = self._responses.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


# Capture-derived response shapes (vectors shortened; shape identical).
CAPTURE_OK = (
    '{"model":"nomic-embed-text","embeddings":[[0.010955912,-0.0087870145,'
    '-0.18144642]],"total_duration":11804881083,"load_duration":11648089583,'
    '"prompt_eval_count":29}'
)
CAPTURE_LEGACY_NO_MODEL = '{"embedding":[0.211626,-0.169731,-3.50485]}'
CAPTURE_ERR_NOT_FOUND = (
    '{"error":"model \\"no-such-model-xyz\\" not found, try pulling it first"}'
)
CAPTURE_ERR_NO_EMBED = (
    '{"error":"This server does not support embeddings. '
    'Start it with `--embeddings`"}'
)


class TestOllamaBackend(unittest.TestCase):
    """T3 — the backend parses exactly the captured shape (FR-2/FR-5)."""

    def test_success_parses_the_captured_shape(self) -> None:
        b = _ShimOllama(responses=[CAPTURE_OK])
        r = b.embed("some composed text")
        self.assertEqual(r.resolved_model, "nomic-embed-text")
        self.assertEqual(len(r.vector), 3)
        self.assertIsInstance(r.vector, tuple)
        self.assertEqual(b.calls[0]["path"], "/api/embed")
        self.assertEqual(b.calls[0]["payload"]["input"], "some composed text")

    def test_resolved_model_is_the_RESPONSE_field_not_the_config(self) -> None:
        # cfg says one thing, the server reports another: the envelope
        # identity is the server's (FR-5).
        b = _ShimOllama(model="configured-name", responses=[CAPTURE_OK])
        self.assertEqual(b.embed("x").resolved_model, "nomic-embed-text")

    def test_legacy_shape_without_model_identity_is_refused(self) -> None:
        # The captured /api/embeddings shape: vector but NO model field.
        # FR-5: no authoritative identity -> no result -- and the
        # configured name is never substituted.
        b = _ShimOllama(model="configured-name",
                        responses=[CAPTURE_LEGACY_NO_MODEL])
        with self.assertRaises(ollama_embed.EmbeddingBackendError) as ctx:
            b.embed("x")
        self.assertIn("no model identity", str(ctx.exception))
        self.assertNotIn("configured-name", str(ctx.exception).split("—")[0])

    def test_error_key_is_a_failed_call_not_semantics(self) -> None:
        for resp in (CAPTURE_ERR_NOT_FOUND, CAPTURE_ERR_NO_EMBED):
            b = _ShimOllama(responses=[resp])
            with self.assertRaises(ollama_embed.EmbeddingBackendError):
                b.embed("x")

    def test_a_chat_model_is_named_as_the_cause_not_a_server_flag(self) -> None:
        # The captured refusal is llama.cpp's wording ("start it with
        # --embeddings"), which no Ollama user can act on; the cause is
        # the model choice, and the error says so and where to fix it.
        b = _ShimOllama(responses=[CAPTURE_ERR_NO_EMBED])
        with self.assertRaises(ollama_embed.EmbeddingBackendError) as cm:
            b.embed("x")
        self.assertIn("is a chat model, not an embedding model", str(cm.exception))
        self.assertIn("Settings → Embeddings", str(cm.exception))
        self.assertNotIn("--embeddings", str(cm.exception))
        # Every other error keeps Ollama's own words.
        self.assertIn("not found, try pulling it first", ollama_embed.explain_ollama_error("m", "model \"m\" not found, try pulling it first"))

    def test_empty_configured_model_refuses_before_any_http(self) -> None:
        # Capture: Ollama has NO default embedding model (`model ''` ->
        # 404). The refusal happens before the wire and guides the
        # operator.
        b = _ShimOllama(model="", responses=[CAPTURE_OK])
        with self.assertRaises(ollama_embed.EmbeddingBackendError) as ctx:
            b.embed("x")
        self.assertEqual(b.calls, [])  # nothing hit the transport
        self.assertIn("embedding.model", str(ctx.exception))

    def test_wrong_embedding_count_is_refused(self) -> None:
        for outer in ('[]', '[[0.1],[0.2]]'):
            b = _ShimOllama(responses=[
                f'{{"model":"m","embeddings":{outer}}}'])
            with self.assertRaises(ollama_embed.EmbeddingBackendError):
                b.embed("x")

    def test_empty_inner_vector_is_refused(self) -> None:
        b = _ShimOllama(responses=['{"model":"m","embeddings":[[]]}'])
        with self.assertRaises(ollama_embed.EmbeddingBackendError):
            b.embed("x")

    def test_non_json_is_refused(self) -> None:
        b = _ShimOllama(responses=['<html>proxy error</html>'])
        with self.assertRaises(ollama_embed.EmbeddingBackendError):
            b.embed("x")

    def test_probe_is_a_real_embed_call(self) -> None:
        # A tags listing cannot prove embedding capability (captured:
        # generative models are listed yet refuse), so probe() embeds.
        b = _ShimOllama(responses=[CAPTURE_OK])
        b.probe()
        self.assertEqual(len(b.calls), 1)
        self.assertEqual(b.calls[0]["path"], "/api/embed")

    def test_transport_failure_surfaces_as_backend_error(self) -> None:
        b = _ShimOllama(responses=[
            ollama_embed.EmbeddingBackendError("ollama unreachable at x")])
        with self.assertRaises(ollama_embed.EmbeddingBackendError):
            b.embed("x")

    # ── FR-9 evidence must survive the backend uncoerced ─────────────
    def test_boolean_element_survives_to_the_validator_and_is_refused(self) -> None:
        # float(True) == 1.0: a coercing backend would launder the
        # boolean into a valid float BEFORE FR-9 could see it. The raw
        # scalar must ride through EmbeddingResult and be refused at the
        # ONE normative validator.
        b = _ShimOllama(responses=['{"model":"m","embeddings":[[0.1,true,0.3]]}'])
        r = b.embed("x")
        self.assertIs(r.vector[1], True)  # retained, not 1.0
        err = validate_envelope(build_envelope(
            r, provider="ollama", embedded_at="2026-09-02T18:00:00+00:00"))
        self.assertIn("boolean", err)

    def test_string_number_survives_to_the_validator_and_is_refused(self) -> None:
        # float("0.2") parses: same laundering hazard, distinct type.
        b = _ShimOllama(responses=['{"model":"m","embeddings":[[0.1,"0.2",0.3]]}'])
        r = b.embed("x")
        self.assertEqual(r.vector[1], "0.2")  # raw string retained
        err = validate_envelope(build_envelope(
            r, provider="ollama", embedded_at="2026-09-02T18:00:00+00:00"))
        self.assertIn("not a number", err)

    def test_valid_floats_pass_backend_then_validator_end_to_end(self) -> None:
        # The uncoerced path must still admit good output.
        b = _ShimOllama(responses=[CAPTURE_OK])
        r = b.embed("x")
        self.assertIsNone(validate_envelope(build_envelope(
            r, provider="ollama", embedded_at="2026-09-02T18:00:00+00:00")))

    # ── FR-8: the configured base URL reaches the wire, via the registry ─
    def test_registry_backend_uses_the_configured_base_url(self) -> None:
        # The runner resolves EmbeddingConfig once and hands base_url to
        # the registry; the backend never reloads config. The pin is on
        # the REQUEST URL, not a private attribute.
        _reset_for_tests()
        self.addCleanup(_reset_for_tests)
        _register.register_all_embeddings()
        backend = get_embedding(
            "ollama", "some-model",
            base_url="http://configured.example:11434",
        )
        seen = []

        def _capture(req, timeout=0):
            seen.append(req.full_url)
            raise ollama_embed.EmbeddingBackendError("stop after capture")

        with mock.patch.object(
            ollama_embed.urllib.request, "urlopen", _capture
        ):
            with self.assertRaises(ollama_embed.EmbeddingBackendError):
                backend.embed("x")
        self.assertEqual(
            seen, ["http://configured.example:11434/api/embed"])


class TestEmbeddingConfig(unittest.TestCase):
    """FR-8: the loader's FULL five-layer precedence, hermetically.

    Hermeticity: the real ~/.cct/session-analytics.json is patched to a
    temp path, the repo .env is replaced by an explicit dict, and every
    real CCT_SA_* variable is REMOVED from the environment before each
    test injects only what it intends — so the developer's machine
    cannot leak into any assertion.
    """

    def _load(self, *, user_json=None, dotenv=None, environ=None, cli=None):
        tmp = Path(tempfile.mkdtemp())
        user_path = tmp / "session-analytics.json"
        if user_json is not None:
            user_path.write_text(json.dumps(user_json), encoding="utf-8")
        base = {k: v for k, v in os.environ.items() if not k.startswith("CCT_SA_")}
        base.update(environ or {})
        with mock.patch.object(cfgmod, "_USER_CONFIG", user_path), \
             mock.patch.object(cfgmod, "parse_env_file",
                               lambda *a, **k: dict(dotenv or {})), \
             mock.patch.dict("os.environ", base, clear=True):
            return cfgmod.load_config(
                extra_overrides={"embedding": cli} if cli is not None else None
            )

    def test_defaults_layer(self) -> None:
        e = self._load().embedding
        self.assertEqual(
            (e.backend, e.model, e.input_cap_chars, e.workers),
            ("ollama", "", 8000, 1),
        )
        self.assertEqual(e.ollama_url, "http://localhost:11434")

    # ── the full five-layer ladder, per the review's discriminators ──
    def test_all_five_layers_cli_wins(self) -> None:
        e = self._load(
            user_json={"embedding": {"model": "B"}},
            dotenv={cfgmod.ENV_EMBED_MODEL: "C"},
            environ={cfgmod.ENV_EMBED_MODEL: "D"},
            cli={"model": "E"},
        ).embedding
        self.assertEqual(e.model, "E")

    def test_without_cli_real_env_wins(self) -> None:
        e = self._load(
            user_json={"embedding": {"model": "B"}},
            dotenv={cfgmod.ENV_EMBED_MODEL: "C"},
            environ={cfgmod.ENV_EMBED_MODEL: "D"},
        ).embedding
        self.assertEqual(e.model, "D")

    def test_without_env_dotenv_wins(self) -> None:
        e = self._load(
            user_json={"embedding": {"model": "B"}},
            dotenv={cfgmod.ENV_EMBED_MODEL: "C"},
        ).embedding
        self.assertEqual(e.model, "C")

    def test_without_dotenv_user_json_wins(self) -> None:
        e = self._load(user_json={"embedding": {"model": "B"}}).embedding
        self.assertEqual(e.model, "B")

    def test_cli_empty_model_is_a_value_not_an_absence(self) -> None:
        # "" means 'the backend default model' — presence, not
        # truthiness, decides whether a layer spoke.
        e = self._load(
            environ={cfgmod.ENV_EMBED_MODEL: "D"},
            cli={"model": ""},
        ).embedding
        self.assertEqual(e.model, "")

    def test_unset_keys_keep_lower_layers(self) -> None:
        e = self._load(
            user_json={"embedding": {"input_cap_chars": 1234}},
            cli={"model": "E"},
        ).embedding
        self.assertEqual(e.model, "E")
        self.assertEqual(e.input_cap_chars, 1234)
        self.assertEqual(e.backend, "ollama")

    # ── defaults.json is the ONLY source of defaults (behavioral) ────
    def test_missing_embedding_block_is_refused_not_reconstructed(self) -> None:
        base_defaults = cfgmod._read_defaults()
        stripped = {k: v for k, v in base_defaults.items() if k != "embedding"}
        with mock.patch.object(cfgmod, "_read_defaults", lambda: stripped):
            with self.assertRaises(ValueError) as ctx:
                self._load()
        self.assertIn("single source of embedding defaults", str(ctx.exception))

    def test_missing_key_is_refused_and_named(self) -> None:
        base_defaults = cfgmod._read_defaults()
        crippled = json.loads(json.dumps(base_defaults))
        del crippled["embedding"]["input_cap_chars"]
        with mock.patch.object(cfgmod, "_read_defaults", lambda: crippled):
            with self.assertRaises(ValueError) as ctx:
                self._load()
        self.assertIn("input_cap_chars", str(ctx.exception))

    def test_packaged_default_flows_from_the_data_file(self) -> None:
        # Replace a packaged default with a sentinel: the loader must
        # surface the sentinel, proving no Python literal recreates
        # "ollama"/8000/1 behind the data file's back.
        base_defaults = cfgmod._read_defaults()
        sentinel = json.loads(json.dumps(base_defaults))
        sentinel["embedding"]["backend"] = "sentinel-backend"
        sentinel["embedding"]["input_cap_chars"] = 4242
        with mock.patch.object(cfgmod, "_read_defaults", lambda: sentinel):
            e = self._load().embedding
        self.assertEqual(e.backend, "sentinel-backend")
        self.assertEqual(e.input_cap_chars, 4242)

    def test_no_literal_defaults_in_the_embedding_package(self) -> None:
        # The behavioral pins above are the real guard; this grep keeps
        # the embedding modules themselves clean too.
        pkg = Path(cfgmod.__file__).parent / "embedding"
        for py in pkg.glob("*.py"):
            text = py.read_text(encoding="utf-8")
            self.assertNotIn("11434", text, f"hardcoded port in {py.name}")
            self.assertNotIn("8000", text, f"hardcoded cap in {py.name}")


if __name__ == "__main__":
    unittest.main()


class TestComposer(unittest.TestCase):
    """T2 — FR-1 (allowlist) and FR-7 (determinism, truncation).

    The fixture DB plants a sensitive marker in EVERY text-bearing
    column outside the allowlist that shares a row or session with the
    composed turns — session metadata, tool I/O, raw-differing
    preview-adjacent fields — so the assertions prove the allowlist,
    not the absence of one lucky string.
    """

    RAW_MARKER = "RAW_TRANSCRIPT_MARKER_9f3"
    PATH_MARKER = "SECRET_PROJECT_PATH_MARKER_a71"
    BENCH_MARKER = "BENCH_RUN_DIR_MARKER_c44"

    def setUp(self) -> None:
        from session_analytics.relational.db import Database, apply_ddl

        tmp = Path(tempfile.mkdtemp(prefix="cct-sa-embed-"))
        self.db = Database.connect(f"sqlite:///{tmp / 'sa.db'}")
        apply_ddl(self.db)
        self.sid = self.db.insert_returning_id(
            "INSERT INTO copilot_session (copilot, session_id, project_path, "
            "benchmark_run_dir, turn_count) VALUES (?, ?, ?, ?, ?) RETURNING id",
            ("claude-code", "sess-1", f"/home/x/{self.PATH_MARKER}",
             f"/runs/{self.BENCH_MARKER}", 3),
        )
        # Turn previews are the ONLY text allowed through. slash_command
        # and uuid carry the raw marker to prove other copilot_turn
        # columns are excluded too.
        for seq, role, preview in (
            (0, "user", "please fix the login bug"),
            (1, "assistant", "reading auth.py and the failing test"),
            (2, "user", ""),          # empty preview: contributes nothing
            (3, "assistant", None),   # NULL preview: contributes nothing
            (4, "assistant", "done - added a null check"),
        ):
            self.db.execute(
                "INSERT INTO copilot_turn (session_id, sequence_num, role, "
                "content_preview, content_length, slash_command, uuid) "
                "VALUES (?, ?, ?, ?, ?, ?, ?)",
                (self.sid, seq, role, preview, len(preview or ""),
                 f"/cmd-{self.RAW_MARKER}", f"uuid-{self.RAW_MARKER}"),
            )
        self.db.commit()
        self.addCleanup(self.db.close)

    def _compose(self, cap=8000):
        from session_analytics.embedding.composer import compose_input

        return compose_input(self.db, self.sid, cap_chars=cap)

    # ── FR-1: the allowlist, proven on planted markers ───────────────
    def test_no_marker_reaches_the_composed_text(self) -> None:
        text = self._compose().text
        for marker in (self.RAW_MARKER, self.PATH_MARKER, self.BENCH_MARKER):
            self.assertNotIn(marker, text)

    def test_preview_text_is_present_and_role_tagged(self) -> None:
        text = self._compose().text
        self.assertIn("user: please fix the login bug", text)
        self.assertIn("assistant: reading auth.py and the failing test", text)

    def test_the_query_names_exactly_the_allowlist(self) -> None:
        # The SQL is generated from COMPOSER_COLUMNS; pin both halves so
        # the constant and the query cannot drift, and no session join
        # sneaks in.
        from session_analytics.embedding import composer

        self.assertEqual(
            composer.COMPOSER_COLUMNS,
            ("sequence_num", "role", "content_preview"),
        )
        sql = composer._SELECT.lower()
        self.assertIn("from copilot_turn", sql)
        self.assertNotIn("join", sql)
        self.assertNotIn("copilot_session", sql)
        for forbidden in ("project_path", "benchmark_run_dir", "slash_command",
                          "uuid", "has_tool_use", "model"):
            self.assertNotIn(forbidden, sql)

    def test_module_source_references_no_forbidden_column(self) -> None:
        from session_analytics.embedding import composer

        src = Path(composer.__file__).read_text(encoding="utf-8")
        # Behaviour is pinned above; this keeps even a second, unused
        # query from appearing without review: exactly one FROM over
        # exactly one table, and it is copilot_turn.
        self.assertEqual(src.lower().count("from copilot_"), 1)
        self.assertIn("from copilot_turn", src.lower())

    # ── FR-7: determinism, ordering, truncation, emptiness ───────────
    def test_byte_identical_on_repeat(self) -> None:
        a, b = self._compose(), self._compose()
        self.assertEqual(a.text, b.text)
        self.assertEqual(a, b)

    def test_ordered_by_sequence_num(self) -> None:
        text = self._compose().text
        self.assertLess(
            text.index("please fix"), text.index("reading auth.py"))
        self.assertLess(
            text.index("reading auth.py"), text.index("null check"))

    def test_empty_and_null_previews_contribute_nothing(self) -> None:
        c = self._compose()
        self.assertEqual(c.turns_used, 3)  # 5 rows, 2 without preview

    def test_truncation_keeps_the_head_and_is_reported(self) -> None:
        full = self._compose().text
        c = self._compose(cap=20)
        self.assertTrue(c.truncated)
        self.assertEqual(c.text, full[:20])
        self.assertFalse(self._compose().truncated)

    def test_cap_boundary_is_not_a_truncation(self) -> None:
        full = self._compose().text
        c = self._compose(cap=len(full))
        self.assertFalse(c.truncated)
        self.assertEqual(c.text, full)

    def test_nonpositive_cap_refused(self) -> None:
        with self.assertRaises(ValueError):
            self._compose(cap=0)

    def test_empty_session_is_unembeddable_not_empty_string(self) -> None:
        sid2 = self.db.insert_returning_id(
            "INSERT INTO copilot_session (copilot, session_id, turn_count) "
            "VALUES (?, ?, ?) RETURNING id",
            ("claude-code", "sess-empty", 0),
        )
        self.db.commit()
        from session_analytics.embedding.composer import compose_input

        c = compose_input(self.db, sid2, cap_chars=8000)
        self.assertTrue(c.unembeddable)
        self.assertEqual(c.text, "")
        self.assertEqual(c.turns_used, 0)

    def test_all_blank_previews_are_unembeddable_too(self) -> None:
        sid3 = self.db.insert_returning_id(
            "INSERT INTO copilot_session (copilot, session_id, turn_count) "
            "VALUES (?, ?, ?) RETURNING id",
            ("claude-code", "sess-blank", 1),
        )
        self.db.execute(
            "INSERT INTO copilot_turn (session_id, sequence_num, role, "
            "content_preview, content_length) VALUES (?, ?, ?, ?, ?)",
            (sid3, 0, "user", "", 0),
        )
        self.db.commit()
        from session_analytics.embedding.composer import compose_input

        self.assertTrue(compose_input(self.db, sid3, cap_chars=100).unembeddable)

    def test_duplicate_sequence_num_is_refused(self) -> None:
        # The schema does not enforce UNIQUE(session_id, sequence_num)
        # and SQL defines no order among ties — so FR-7's byte-identical
        # promise fails closed rather than depending on the query plan.
        sid4 = self.db.insert_returning_id(
            "INSERT INTO copilot_session (copilot, session_id, turn_count) "
            "VALUES (?, ?, ?) RETURNING id",
            ("claude-code", "sess-dup", 2),
        )
        for role, preview in (("user", "A"), ("assistant", "B")):
            self.db.execute(
                "INSERT INTO copilot_turn (session_id, sequence_num, role, "
                "content_preview, content_length) VALUES (?, ?, ?, ?, ?)",
                (sid4, 2, role, preview, 1),
            )
        self.db.commit()
        from session_analytics.embedding.composer import compose_input

        with self.assertRaises(ValueError) as ctx:
            compose_input(self.db, sid4, cap_chars=8000)
        self.assertIn("duplicate sequence_num 2", str(ctx.exception))

    def test_duplicate_refused_even_when_one_side_has_no_preview(self) -> None:
        # The malformation is in the SEQUENCING, not the text: a
        # preview-less duplicate is refused too, so the check cannot be
        # weakened to composed rows only.
        sid5 = self.db.insert_returning_id(
            "INSERT INTO copilot_session (copilot, session_id, turn_count) "
            "VALUES (?, ?, ?) RETURNING id",
            ("claude-code", "sess-dup-null", 2),
        )
        for preview in ("real text", None):
            self.db.execute(
                "INSERT INTO copilot_turn (session_id, sequence_num, role, "
                "content_preview, content_length) VALUES (?, ?, ?, ?, ?)",
                (sid5, 0, "user", preview, len(preview or "")),
            )
        self.db.commit()
        from session_analytics.embedding.composer import compose_input

        with self.assertRaises(ValueError):
            compose_input(self.db, sid5, cap_chars=8000)


class _CountingBackend:
    """T4 shim: counts EVERY call (probe included) and serves canned
    EmbeddingResults or raises."""

    def __init__(self, results=(), probe_error=None):
        self.probe_calls = 0
        self.embed_calls: list[str] = []
        self._results = list(results)
        self._probe_error = probe_error

    def probe(self):
        self.probe_calls += 1
        if self._probe_error is not None:
            raise self._probe_error

    def embed(self, text):
        self.embed_calls.append(text)
        if not self._results:
            raise AssertionError("backend shim exhausted")
        nxt = self._results.pop(0)
        if isinstance(nxt, Exception):
            raise nxt
        return nxt


def _ok_result(model="nomic-embed-text"):
    return EmbeddingResult(vector=(0.1, -0.2, 0.3), resolved_model=model)


class TestRunner(unittest.TestCase):
    """T4 — FR-6 executed literally, pinned per lifecycle step."""

    def setUp(self) -> None:
        from session_analytics.config import EmbeddingConfig
        from session_analytics.relational.db import Database, apply_ddl

        tmp = Path(tempfile.mkdtemp(prefix="cct-sa-embedrun-"))
        self.dsn = f"sqlite:///{tmp / 'sa.db'}"
        self.db = Database.connect(self.dsn)
        apply_ddl(self.db)
        self.addCleanup(self.db.close)
        self.cfg = EmbeddingConfig(
            backend="counting", model="cfg-model",
            ollama_url="http://cfg.example:11434",
            input_cap_chars=8000, workers=1,
        )
        from session_analytics.embedding.registry import (
            _reset_for_tests, register_embedding)

        _reset_for_tests()
        self.addCleanup(_reset_for_tests)
        self._backends: list[_CountingBackend] = []
        self._next = []  # (results, probe_error) for the next construction
        self._factory_kwargs: list[dict] = []

        def factory(model, *, base_url=""):
            self._factory_kwargs.append({"model": model, "base_url": base_url})
            b = _CountingBackend(*self._next[0]) if self._next else _CountingBackend()
            self._backends.append(b)
            return b

        register_embedding("counting", factory)

    def _mk_session(self, key, previews=("hello world",), embedding=None):
        sid = self.db.insert_returning_id(
            "INSERT INTO copilot_session (copilot, session_id, turn_count, "
            "session_embedding) VALUES (?, ?, ?, ?) RETURNING id",
            ("claude-code", key, len(previews), embedding),
        )
        for i, p in enumerate(previews):
            self.db.execute(
                "INSERT INTO copilot_turn (session_id, sequence_num, role, "
                "content_preview, content_length) VALUES (?, ?, ?, ?, ?)",
                (sid, i, "user", p, len(p or "")),
            )
        self.db.commit()
        return sid

    def _stored(self, sid):
        return self.db.query_one(
            "SELECT session_embedding FROM copilot_session WHERE id = ?",
            (sid,))[0]

    def _run(self, **kw):
        from session_analytics.embedding.runner import run_embed

        return run_embed(self.db, self.cfg, **kw)

    # ── the lifecycle, step by step ──────────────────────────────────
    def test_happy_path_embeds_and_writes_a_valid_envelope(self) -> None:
        sid = self._mk_session("s1")
        self._next = [([_ok_result()], None)]
        stats = self._run()
        self.assertEqual(stats.embedded, 1)
        env = json.loads(self._stored(sid))
        self.assertIsNone(validate_envelope(env))
        self.assertEqual(env["model"], "nomic-embed-text")  # resolved, not cfg
        self.assertEqual(env["provider"], "counting")

    def test_progress_after_every_session_and_each_envelope_committed_as_written(self) -> None:
        # The Analysis page shows "12 of 57"; a run stopped midway keeps
        # what it embedded (it used to commit once at the end).
        s1, s2, s3 = self._mk_session("p1"), self._mk_session("p2"), self._mk_session("p3")
        self._next = [([_ok_result(), RuntimeError("model unloaded"), _ok_result()], None)]
        seen = []

        def progress(st):
            seen.append((st.done, st.total, st.embedded, st.failed, st.last_error))
            if st.done == 1:
                # observed from ANOTHER connection: the first envelope is
                # already durable while the run is still going
                from session_analytics.relational.db import Database as _Db

                other = _Db.connect(self.dsn)
                try:
                    self.assertIsNotNone(other.query_one(
                        "SELECT session_embedding FROM copilot_session WHERE id = ?", (s1,))[0])
                finally:
                    other.close()

        stats = self._run(progress=progress)
        self.assertEqual([(d, t) for d, t, *_ in seen], [(1, 3), (2, 3), (3, 3)])
        self.assertEqual((stats.embedded, stats.failed, stats.total, stats.done), (2, 1, 3, 3))
        self.assertIn("model unloaded", stats.last_error)
        self.assertIn(f"session {s2}", stats.last_error)
        self.assertEqual(stats.as_dict()["done"], 3)
        self.assertIsNone(self._stored(s2))
        self.assertIsNotNone(self._stored(s3))

    def test_no_work_second_run_contacts_backend_zero_times(self) -> None:
        self._mk_session("s1")
        self._next = [([_ok_result()], None)]
        self._run()
        first_backend = self._backends[-1]
        stats2 = self._run()
        # ZERO backend calls including the probe: no NEW backend was
        # even constructed, and the first one saw no more calls.
        self.assertEqual(len(self._backends), 1)
        self.assertEqual(first_backend.probe_calls, 1)
        self.assertEqual(len(first_backend.embed_calls), 1)
        self.assertEqual(stats2.skipped_existing, 1)

    def test_existing_envelope_untouched_without_overwrite(self) -> None:
        prior = json.dumps(_valid_envelope())
        sid = self._mk_session("s1", embedding=prior)
        stats = self._run()
        self.assertEqual(self._stored(sid), prior)  # byte-identical
        self.assertEqual(stats.skipped_existing, 1)
        self.assertEqual(self._backends, [])  # no work -> no backend

    def test_overwrite_failed_embed_preserves_exact_prior_value(self) -> None:
        prior = json.dumps(_valid_envelope())
        sid = self._mk_session("s1", embedding=prior)
        self._next = [([RuntimeError("backend exploded")], None)]
        stats = self._run(overwrite=True)
        self.assertEqual(stats.failed, 1)
        self.assertEqual(self._stored(sid), prior)  # exact value survives

    def test_probe_failure_refuses_the_pass_with_zero_writes(self) -> None:
        sid = self._mk_session("s1")
        self._next = [([], RuntimeError("unreachable"))]
        with self.assertRaises(RuntimeError):
            self._run()
        self.assertIsNone(self._stored(sid))
        self.assertEqual(self._backends[-1].embed_calls, [])

    def test_unembeddable_session_counted_without_calling_embed(self) -> None:
        sid = self._mk_session("s-empty", previews=("",))
        self._next = [([], None)]  # probe ok; embed would blow the shim
        stats = self._run()
        self.assertEqual(stats.unembeddable, 1)
        self.assertEqual(self._backends[-1].embed_calls, [])
        self.assertIsNone(self._stored(sid))

    def test_malformed_backend_result_is_refused_by_fr9_and_nothing_written(self) -> None:
        sid = self._mk_session("s1")
        bad = EmbeddingResult(vector=(0.1, True, 0.3), resolved_model="m")
        self._next = [([bad], None)]
        stats = self._run()
        self.assertEqual(stats.failed, 1)
        self.assertIsNone(self._stored(sid))

    def test_duplicate_sequence_num_fails_that_session_only(self) -> None:
        sid_bad = self._mk_session("s-dup")
        self.db.execute(
            "INSERT INTO copilot_turn (session_id, sequence_num, role, "
            "content_preview, content_length) VALUES (?, ?, ?, ?, ?)",
            (sid_bad, 0, "assistant", "tie", 3))
        self.db.commit()
        sid_ok = self._mk_session("s-ok")
        self._next = [([_ok_result()], None)]
        stats = self._run()
        self.assertEqual((stats.failed, stats.embedded), (1, 1))
        self.assertIsNone(self._stored(sid_bad))
        self.assertIsNotNone(self._stored(sid_ok))

    def test_skipped_distribution_reads_stored_envelopes_only(self) -> None:
        self._mk_session("a", embedding=json.dumps(_valid_envelope()))
        self._mk_session("b", embedding=json.dumps(
            _valid_envelope(model="other-model")))
        self._mk_session("c", embedding="not json at all")
        stats = self._run()
        self.assertEqual(stats.skipped_existing, 3)
        self.assertEqual(stats.skipped_existing_models, {
            "nomic-embed-text": 1, "other-model": 1, "(invalid-envelope)": 1,
        })
        # and nothing was inferred from the CONFIGURED model:
        self.assertNotIn("cfg-model", stats.skipped_existing_models)

    def test_truncation_is_counted_and_still_embeds(self) -> None:
        from dataclasses import replace

        self.cfg = replace(self.cfg, input_cap_chars=4)
        sid = self._mk_session("s1", previews=("a rather long preview",))
        self._next = [([_ok_result()], None)]
        stats = self._run()
        self.assertEqual((stats.truncated, stats.embedded), (1, 1))
        self.assertIsNotNone(self._stored(sid))

    def test_backend_is_constructed_with_the_resolved_config(self) -> None:
        self._mk_session("s1")
        self._next = [([_ok_result()], None)]
        self._run()
        self.assertEqual(self._factory_kwargs, [{
            "model": "cfg-model", "base_url": "http://cfg.example:11434"}])


class TestEmbedCli(unittest.TestCase):
    """T4 — the CLI seam: flags → extra_overrides → runner; exit codes."""

    def _main(self, argv, run_stub):
        from session_analytics import cli as climod

        captured = {}

        def fake_run_embed(db, embedding_cfg, **kw):
            captured["cfg"] = embedding_cfg
            captured["kw"] = kw
            return run_stub()

        import session_analytics.embedding.runner as runner_mod
        tmp = Path(tempfile.mkdtemp(prefix="cct-sa-embedcli-"))
        dsn = f"sqlite:///{tmp / 'sa.db'}"
        base = {k: v for k, v in os.environ.items()
                if not k.startswith("CCT_SA_")}
        with mock.patch.object(runner_mod, "run_embed", fake_run_embed), \
             mock.patch.object(cfgmod, "_USER_CONFIG",
                               tmp / "session-analytics.json"), \
             mock.patch.object(cfgmod, "parse_env_file", lambda *a, **k: {}), \
             mock.patch.dict("os.environ", base, clear=True):
            rc = climod.main(["embed", "--dsn", dsn, *argv])
        return rc, captured

    def test_cli_flags_reach_the_resolved_config(self) -> None:
        from session_analytics.embedding.runner import EmbedStats

        rc, cap = self._main(
            ["--model", "cli-model", "--base-url", "http://cli.example:9999",
             "--input-cap", "1234"],
            EmbedStats,
        )
        self.assertEqual(rc, 0)
        self.assertEqual(cap["cfg"].model, "cli-model")
        self.assertEqual(cap["cfg"].ollama_url, "http://cli.example:9999")
        self.assertEqual(cap["cfg"].input_cap_chars, 1234)

    def test_failed_nonzero_exit(self) -> None:
        from session_analytics.embedding.runner import EmbedStats

        rc, _ = self._main([], lambda: EmbedStats(failed=1))
        self.assertNotEqual(rc, 0)
        rc_ok, _ = self._main([], lambda: EmbedStats(embedded=2))
        self.assertEqual(rc_ok, 0)

    def test_refused_pass_is_runtime_error_exit(self) -> None:
        def boom():
            raise RuntimeError("probe refused")

        rc, _ = self._main([], boom)
        self.assertEqual(rc, 3)  # EXIT_RUNTIME
