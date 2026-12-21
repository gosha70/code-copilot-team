# session_analytics.snapshot — one Studio view as one HTML file (#571).
#
# The file can be forwarded to anyone. Three things decide what is in it:
# the fixed field lists in ``views``, each project's current settings
# (``OutboundPolicy``, as for export, MCP and Ask), and the scrub routing
# evidence is published through, over every string.

from __future__ import annotations

import json
import os
import re
from contextlib import contextmanager
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from benchmark_runner.routing_eval.redaction import scrub

from .. import constants as C
from ..ingest.redaction import OutboundPolicy
from ..relational.db import DIALECT_SQLITE, Database
from . import page
from .views import VIEWS, Options, SnapshotError

__all__ = ["Options", "Snapshot", "SnapshotError", "build"]

# Any home folder, not only the exporter's: a shared store holds other
# people's project paths, and the name in one says who they are.
_ANY_HOME = re.compile(r"(?<![\w./\\-])(?:[A-Za-z]:)?[\\/](?:Users|home)[\\/][^\\/\s\"'<>]+(?![^\\/\s\"'<>])")


@dataclass(frozen=True)
class Snapshot:
    html: str
    summary: str  # one line for the terminal, counts only (FR-018)


def _cct_version() -> str:
    from ..home import cct_home_path

    try:
        doc = json.loads(cct_home_path("harness.json").read_text(encoding="utf-8"))
        return str(doc[C.HARNESS_KEY_CCT_VERSION])
    except (OSError, ValueError, KeyError, TypeError):
        return "unknown"


def _locations(cfg: Any) -> list[str]:
    """The store and the configured roots, in the forms a string could carry
    them (FR-015). No listed field holds one; this is the second guard. Each
    path is resolved the way its reader opens it (relative paths against the
    working directory); only the filesystem root itself names nothing."""
    from ..api.auto_build import resolve_root
    from ..relational.db import SQLITE_MEMORY, is_sqlite_dsn, sqlite_target

    out = {str(cfg.dsn)} if cfg.dsn else set()
    paths: list[str] = []
    if is_sqlite_dsn(cfg.dsn):
        target = sqlite_target(cfg.dsn)
        if target != SQLITE_MEMORY:
            paths.append(target)
    paths.extend(str(root) for root in (
        cfg.benchmark_runs_root, cfg.routing_calibration.get("root"), *cfg.routing_evidence_roots,
        str(resolve_root(cfg.auto_build)),
    ) if root)
    for raw in paths:
        p = Path(raw).expanduser()
        if not p.is_absolute():
            p = Path(os.path.abspath(p))
        if len(p.parts) <= 1:   # "/" alone would blank every slash in the file
            continue
        out.update((raw, str(p), str(p.resolve())))
    return sorted(out - {""})


@contextmanager
def _read_snapshot(db: Database):
    """One consistent database snapshot for the policy and the view (FR-011):
    a session committed between the two reads must not enter the file."""
    if db.dialect == DIALECT_SQLITE:
        started = False
        if not getattr(db.conn, "in_transaction", False):
            db.execute("BEGIN")
            started = True
        try:
            yield
        finally:
            if started:
                db.rollback()
        return
    db.rollback()
    db.execute("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY")
    try:
        yield
    finally:
        db.rollback()


def _clean(value: Any, secrets: list[str]) -> Any:
    """``scrub`` over every string, dict keys included (a view can key by
    data), then any home folder written as ``~``."""
    if isinstance(value, dict):
        return {_clean(k, secrets): _clean(v, secrets) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v, secrets) for v in value]
    if isinstance(value, str):
        return _ANY_HOME.sub("~", scrub(value, secret_values=secrets))
    return value


def build(db: Database, cfg: Any, view: str, opts: Options, *, now: Optional[datetime] = None) -> Snapshot:
    now = (now or datetime.now(timezone.utc)).astimezone(timezone.utc)
    with _read_snapshot(db):
        policy = OutboundPolicy.load(db, cfg)
        made = VIEWS[view](db, cfg, policy, opts, now)
    meta = {
        "view": view,
        "id": opts.id,
        "exported_at": now.strftime("%Y-%m-%d %H:%M:%S UTC"),
        "store": db.dialect,
        "cct_version": _cct_version(),
        "session_text": opts.with_text,
        "sessions_left_out": made.left_out,
    }
    secrets = _locations(cfg)
    html = page.render(_clean(meta, secrets), _clean(made.data, secrets))
    summary = (
        f"export: {view} snapshot: {made.left_out} session{'' if made.left_out == 1 else 's'} left out "
        f"(project opted out); session text {'included' if opts.with_text else 'left out'}"
    )
    return Snapshot(html, summary)
