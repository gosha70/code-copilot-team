# session_analytics.sources.auto_build — the auto-build ledger as runs (#583).
#
# This phase defines only the run key (plan D19); the ledger source
# arrives in phase 6.

from __future__ import annotations

RUN_KEY_SEP = ":"


def auto_build_run_key(feature_id: str, attempt_id: str) -> str:
    """The ``Run.run_key`` of an auto-build attempt: ``<feature_id>:<attempt_id>``.
    The only place the key is built.

    The key splits at its LAST separator, so it is unambiguous exactly when
    ``attempt_id`` has none (the driver's ids are ``$$-$RANDOM$RANDOM``): that
    is refused (``ValueError``), as is an empty or non-string part.
    ``feature_id`` is user-chosen and may contain the separator."""
    for name, part in (("feature_id", feature_id), ("attempt_id", attempt_id)):
        if not isinstance(part, str) or not part:
            raise ValueError(f"an auto-build run key needs a non-empty {name}, got {part!r}")
    if RUN_KEY_SEP in attempt_id:
        raise ValueError(
            f"attempt_id {attempt_id!r} contains {RUN_KEY_SEP!r}, so the run key "
            "'<feature_id>:<attempt_id>' would be ambiguous"
        )
    return f"{feature_id}{RUN_KEY_SEP}{attempt_id}"
