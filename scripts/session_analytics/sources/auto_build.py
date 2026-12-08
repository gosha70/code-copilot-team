# session_analytics.sources.auto_build — the auto-build ledger as runs (#583).
#
# This phase defines only the run key (plan D19); the ledger source
# arrives in phase 6.

from __future__ import annotations

RUN_KEY_SEP = ":"


def auto_build_run_key(feature_id: str, attempt_id: str) -> str:
    """The ``Run.run_key`` of an auto-build attempt: ``<feature_id>:<attempt_id>``.
    The only place the key is built."""
    return f"{feature_id}{RUN_KEY_SEP}{attempt_id}"
