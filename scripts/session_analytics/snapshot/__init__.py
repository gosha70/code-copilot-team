# session_analytics.snapshot — one Studio view as one HTML file (#571).
#
# The file can be forwarded to anyone. Three things decide what is in it:
# the fixed field lists in ``views``, each project's current settings
# (``OutboundPolicy``, as for export, MCP and Ask), and the scrub routing
# evidence is published through, over every string.

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from benchmark_runner.routing_eval.redaction import scrub

from .. import constants as C
from ..ingest.redaction import OutboundPolicy
from ..relational.db import Database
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
    them (FR-015). No listed field holds one; this is the second guard. Only
    absolute ones: a default like ``.cct`` names nothing about this machine."""
    from ..api.auto_build import resolve_root

    roots = [
        cfg.benchmark_runs_root, cfg.routing_calibration.get("root"), *cfg.routing_evidence_roots,
        str(resolve_root(cfg.auto_build)),
    ]
    if cfg.dsn.startswith("sqlite:"):
        roots.append("/" + cfg.dsn.split(":", 1)[1].lstrip("/"))
    out = {cfg.dsn}
    for root in roots:
        # A root of "/" or "/tmp" would blank out unrelated text.
        if root and Path(str(root)).is_absolute() and len(Path(str(root)).parts) > 2:
            out.update((str(root), str(Path(str(root)).resolve())))
    return sorted(out - {""})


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
