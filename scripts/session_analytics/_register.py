# session_analytics._register — explicit source + judge registration.
#
# Built-ins are registered here, one call each, so the built-in set is
# grep-able from a single file. Mirrors benchmark_runner._register.
# A source shipped outside this repository registers through an
# ``agentic_records.sources`` entry point (#583), loaded at the end of
# ``register_all()`` — nobody edits this file to add one.
#
# The pipeline's primary target is Claude Code (the analyzer this tool
# implements). Aider is the secondary multi-copilot example. A generic
# stream-json source for Kiro ships here (kiro-stream-json, read from a
# configured root); harness-specific Kiro sources stay in their consumer and
# register through an ``agentic_records.sources`` entry point.
# Judges (M3): ``ollama`` (local-only default) and ``claude-code`` (reuses
# the benchmark headless invocation).

from __future__ import annotations

_REGISTERED = False
_FAILURE: Exception | None = None


def register_all() -> None:
    """Idempotent. The CLI calls this once before parsing args. A call
    after a failed one raises the same error again, never a duplicate
    built-in."""
    global _REGISTERED, _FAILURE
    if _REGISTERED:
        return
    if _FAILURE is not None:
        raise _FAILURE
    try:
        _register_everything()
    except Exception as exc:
        _FAILURE = exc
        raise
    _REGISTERED = True


def _register_everything() -> None:
    from .adapters import claude_code as claude_code_adapter
    claude_code_adapter.register()
    from .adapters import aider as aider_adapter
    aider_adapter.register()
    from .adapters import pi as pi_adapter
    pi_adapter.register()
    from .adapters import kiro_stream_json as kiro_adapter
    kiro_adapter.register()

    # The auto-build ledgers as Runs (#583). `ingest` skips this source
    # (DEDICATED_RUN_SOURCES): `session-analytics expectations` drives it
    # with the ledger root.
    from . import constants as C
    from .registry import register_source
    from .sources.auto_build import AutoBuildLedgerSource
    register_source(C.SOURCE_AUTO_BUILD, AutoBuildLedgerSource)

    # Benchmark attempts as Runs (#583), likewise: `session-analytics
    # correlate` drives it with the runs root.
    from .sources.benchmark import BenchmarkRunSource
    register_source(C.SOURCE_BENCHMARK, BenchmarkRunSource)

    # Judges (M3): ollama (local-only default) + claude-code (cloud opt-in).
    from .judge import _register as judge_register
    judge_register.register_all_judges()

    # Embedding backends (#285): ollama (local-only default).
    from .embedding import _register as embedding_register
    embedding_register.register_all_embeddings()

    # The record contract's built-in evaluators (#583), explicitly and
    # never through the package's own entry points.
    from agentic_records.builtin import register_builtins
    register_builtins()

    # Out-of-tree sources, evaluators, projectors and sinks (#583).
    from agentic_records.registry import load_entry_points
    load_entry_points()


def unregister_all_for_tests() -> None:
    """Reset for test isolation. The test harness calls this."""
    global _REGISTERED, _FAILURE
    # Resets this package's registry and the record contract's.
    from .registry import _reset_for_tests
    _reset_for_tests()
    try:
        from .judge.registry import _reset_for_tests as _reset_judges
        _reset_judges()
    except ImportError:
        pass
    try:
        from .embedding.registry import _reset_for_tests as _reset_embeddings
        _reset_embeddings()
    except ImportError:
        pass
    _REGISTERED = False
    _FAILURE = None
