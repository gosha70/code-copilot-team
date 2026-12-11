# session_analytics.ingest.incremental — incremental-ingest gating.
#
# A session is (re)ingested only when one of its source files is new or has a
# newer mtime than what ``ingest_state`` recorded. ``--full`` bypasses the
# gate; idempotent upsert makes a full re-parse safe.
#
# The gate decides per ref. A file that more than one ref names (a stream
# file holding several sessions: one ref per session, each with the same
# file) is recorded once per ref, under the file's path and the ref's native
# id, so one ref being recorded never makes another look unchanged. A file
# only one ref names keeps the plain path as its key, as it always had.

from __future__ import annotations

from pathlib import Path
from typing import Collection, Iterable

from .. import constants as C
from ..contracts import SessionRef
from . import scrub
from ..relational.db import Database


#: Joins a shared file's path and the native id of the ref it is recorded for.
REF_KEY_SEP = "::session::"


def shared_files(refs: Iterable[SessionRef]) -> frozenset[Path]:
    """The files more than one of ``refs`` names (``refs`` is everything
    discovered, not what a selection kept: a file is shared whether or not
    its other refs are loaded now)."""
    owners: dict[Path, set[str]] = {}
    for ref in refs:
        for path in ref.source_files:
            owners.setdefault(path, set()).add(ref.native_session_id)
    return frozenset(path for path, ids in owners.items() if len(ids) > 1)


def ref_keys(ref: SessionRef, shared: Collection[Path]) -> list[str]:
    """The bookkeeping key of each of ``ref``'s files (shared by ingest and archive)."""
    # The key is written to a text column: a path with a character the store
    # cannot hold (a lone surrogate from an undecodable file name) is keyed by
    # its storable form.
    return [
        scrub.clean_text(
            f"{path}{REF_KEY_SEP}{ref.native_session_id}" if path in shared else str(path),
            scrub.Tally())
        for path in ref.source_files
    ]


def should_ingest(
    db: Database, ref: SessionRef, *, full: bool, shared: Collection[Path] = ()
) -> bool:
    if full:
        return True
    recorded = _recorded_mtime(db, ref, shared)
    if recorded is None:
        return True
    # Re-ingest if any contributing file is newer than the last record.
    return ref.latest_mtime > recorded + C.MTIME_EPSILON


def record_ingested(db: Database, ref: SessionRef, shared: Collection[Path] = ()) -> None:
    now = _now_iso()
    for path, key in zip(ref.source_files, ref_keys(ref, shared)):
        mtime = path.stat().st_mtime if path.exists() else ref.latest_mtime
        db.execute(
            """
            INSERT INTO ingest_state
                (copilot, source_file, last_mtime, last_byte_offset,
                 last_session_id, ingested_at)
            VALUES (?, ?, ?, 0, ?, ?)
            ON CONFLICT (copilot, source_file) DO UPDATE SET
                last_mtime=excluded.last_mtime,
                last_session_id=excluded.last_session_id,
                ingested_at=excluded.ingested_at
            """,
            (ref.copilot, key, mtime, scrub.clean_text(ref.native_session_id, scrub.Tally()), now),
        )


def _recorded_mtime(db: Database, ref: SessionRef, shared: Collection[Path]):
    keys = ref_keys(ref, shared)
    placeholders = ",".join("?" for _ in ref.source_files)
    if not placeholders:
        return None
    row = db.query_one(
        f"""
        SELECT MIN(last_mtime) FROM ingest_state
        WHERE copilot = ? AND source_file IN ({placeholders})
        """,
        (ref.copilot, *keys),
    )
    if row is None or row[0] is None:
        return None
    # Require a record for EVERY source file; a newly-added continuation
    # file (not yet recorded) should force a re-ingest.
    count_row = db.query_one(
        f"""
        SELECT COUNT(*) FROM ingest_state
        WHERE copilot = ? AND source_file IN ({placeholders})
        """,
        (ref.copilot, *keys),
    )
    if count_row and count_row[0] < len(ref.source_files):
        return None
    return float(row[0])


def _now_iso() -> str:
    from datetime import datetime, timezone

    return datetime.now(timezone.utc).isoformat()
