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
from contextvars import ContextVar
from dataclasses import dataclass
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Optional

from benchmark_runner.routing_eval.redaction import REDACTED, scrub

from .. import constants as C
from ..ingest.redaction import OutboundPolicy
from ..relational.db import DIALECT_SQLITE, Database
from . import page
from .views import DataKeys, VIEWS, Options, SnapshotError

__all__ = ["Options", "Snapshot", "SnapshotError", "build"]

# Any home folder, not only the exporter's: a shared store holds other
# people's project paths, and the name in one says who they are. A path may
# carry leading directories or a file:// scheme; the user segment runs to the
# next separator (a Windows name may contain spaces).
_ANY_HOME = re.compile(
    r'(?<![\w./:-])'
    r'(?:file:/+|[A-Za-z]:[\\/]+|[/\\]+)'
    r'(?:[^\\/\s"\'<>]+[/\\]+)*?'
    r'(?:Users|home)[/\\]+'
    r'[^\\/\s"\'<>]+(?:[ \t]+[^\\/\s"\'<>]+)*'
)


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


def _path_entries(cfg: Any) -> list[tuple[str, bool]]:
    """(form, is_file): the store path and configured roots, in the forms a
    string can carry them (FR-015). Paths resolve in the reader's physical
    order (symlinks before "..", relative paths against the working
    directory); configured spellings such as ``~/root`` are kept. Only the
    filesystem root itself names nothing."""
    from ..api.auto_build import resolve_root
    from ..relational.db import SQLITE_MEMORY, is_sqlite_dsn, sqlite_target

    raws: list[tuple[str, bool, bool]] = []   # raw, expand ~, is a file
    if is_sqlite_dsn(cfg.dsn):
        target = sqlite_target(cfg.dsn)
        if target != SQLITE_MEMORY:
            raws.append((target, False, True))   # sqlite3 does not expand ~
    for root in (
        cfg.benchmark_runs_root, cfg.routing_calibration.get("root"), *cfg.routing_evidence_roots,
        str(resolve_root(cfg.auto_build)),
    ):
        if root:
            raws.append((str(root), True, False))
    out: list[tuple[str, bool]] = []
    seen: dict[str, int] = {}

    def add(form: str, is_file: bool) -> None:
        if not form:
            return
        if form in seen:
            if is_file:
                out[seen[form]] = (form, True)
            return
        seen[form] = len(out)
        out.append((form, is_file))

    for raw, expand, is_file in raws:
        p = Path(raw).expanduser() if expand else Path(raw)
        physical = Path(os.path.realpath(p))
        if len(physical.parts) <= 1:
            continue
        add(str(physical), is_file)
        spelled = str(p)
        add(spelled, is_file)
        if raw != spelled:
            add(raw, is_file)   # configured spelling, e.g. ~/root
    return out


def _path_forms(cfg: Any) -> list[str]:
    return [form for form, _ in _path_entries(cfg)]


def _locations(cfg: Any) -> list[str]:
    """The literals the redaction list names: the DSN and the path forms."""
    forms = list(_path_forms(cfg))
    if cfg.dsn:
        forms.append(str(cfg.dsn))
    return sorted(set(forms))


def _path_pattern(form: str, is_file: bool = False) -> re.Pattern[str]:
    """A path-aware matcher for one form: never a bare word or identifier.
    A SQLite sidecar suffix belongs to the path; a trailing sentence period is
    a boundary, an extension (``.bak``) is not."""
    esc = re.escape(form.rstrip("/\\") or form)
    absolute = form.startswith("/") or (len(form) > 2 and form[1] == ":" and form[2] in "\\/")
    if absolute or "/" in form or "\\" in form or is_file:
        return re.compile(r"(?<![\w.-])" + esc + r"(?:-wal|-shm|-journal)?(?![\w-]|\.\w)")
    # single-component relative root: "runs" matches runs/... but never "runs"
    return re.compile(r"(?<![\w.-])" + esc + r"(?=[\\/])")


def _path_patterns(cfg: Any) -> list[re.Pattern[str]]:
    entries = sorted(_path_entries(cfg), key=lambda item: -len(item[0]))
    return [_path_pattern(form, is_file) for form, is_file in entries]


_PATH_CONTEXT: ContextVar[tuple[re.Pattern[str], ...]] = ContextVar("snapshot_path_patterns", default=())
# Inside a snapshot build the dict keys are schema keys and view identifiers:
# scrub values only, so a configured path named like a view ("runs") cannot
# rename the renderer's own fields.
_CLEAN_KEYS: ContextVar[bool] = ContextVar("snapshot_clean_keys", default=True)
_LABEL_MAP: ContextVar[Optional[dict[str, str]]] = ContextVar("snapshot_label_map", default=None)


@contextmanager
def _label_scope(mapping: dict[str, str]):
    token = _LABEL_MAP.set(mapping)
    try:
        yield
    finally:
        _LABEL_MAP.reset(token)


@contextmanager
def _path_scope(cfg: Any):
    token = _PATH_CONTEXT.set(tuple(_path_patterns(cfg)))
    keys_token = _CLEAN_KEYS.set(False)
    try:
        yield
    finally:
        _CLEAN_KEYS.reset(keys_token)
        _PATH_CONTEXT.reset(token)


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


def _clean_text(text: str, secrets: list[str], patterns: tuple[re.Pattern[str], ...]) -> str:
    # The full DSN first: substituting a path inside it would break the
    # literal match and could leave a password in the page.
    for secret in sorted({s for s in secrets if s}, key=len, reverse=True):
        text = text.replace(secret, REDACTED)
    for pattern in patterns:
        text = pattern.sub(REDACTED, text)
    return _ANY_HOME.sub("~", scrub(text, secret_values=()))


def _assign_labels(originals: Any, secrets: list[str],
                   patterns: tuple[re.Pattern[str], ...]) -> dict[str, str]:
    """One original-to-cleaned label map, assigned in sorted order with a
    numbered suffix on collisions so the same label is consistent everywhere
    and no figure is lost."""
    mapping: dict[str, str] = {}
    used: set[str] = set()
    for original in sorted(originals):
        cleaned = _clean_text(original, secrets, patterns)
        base, n = cleaned, 2
        while cleaned in used:
            cleaned = f"{base} ({n})"
            n += 1
        used.add(cleaned)
        mapping[original] = cleaned
    return mapping


def _collect_data_labels(value: Any, seen: set[str]) -> None:
    if isinstance(value, DataKeys):
        for k in value:
            if isinstance(k, str):
                seen.add(k)
        for v in value.values():
            _collect_data_labels(v, seen)
    elif isinstance(value, dict):
        for v in value.values():
            _collect_data_labels(v, seen)
    elif isinstance(value, (list, tuple)):
        for v in value:
            _collect_data_labels(v, seen)


def _build_label_map(data: Any, secrets: list[str],
                     patterns: tuple[re.Pattern[str], ...]) -> dict[str, str]:
    seen: set[str] = set()
    _collect_data_labels(data, seen)
    return _assign_labels(seen, secrets, patterns)


def _clean_data_keys(value: DataKeys, secrets: list[str],
                     patterns: tuple[re.Pattern[str], ...]) -> dict[str, Any]:
    labels = _LABEL_MAP.get()
    if labels is None:
        labels = _assign_labels([k for k in value if isinstance(k, str)], secrets, patterns)
    out: dict[str, Any] = {}
    for k, v in value.items():
        if isinstance(k, str):
            key = labels.get(k, _clean_text(k, secrets, patterns))
        else:
            key = k
        out[key] = _clean(v, secrets, patterns)
    return out


def _clean(value: Any, secrets: list[str], path_patterns: Optional[list[re.Pattern[str]]] = None) -> Any:
    """Path-aware location redaction, then ``scrub`` over every string, dict
    keys included outside a snapshot build (a view can key by data), then any
    home folder as ``~``. Inside ``_path_scope`` fixed schema keys and view
    identifiers stay as they are while values are scrubbed; ``DataKeys``
    labels from ``Each`` mappings are scrubbed like values."""
    patterns = _PATH_CONTEXT.get() if path_patterns is None else tuple(path_patterns)
    if isinstance(value, DataKeys):
        return _clean_data_keys(value, secrets, patterns)
    if isinstance(value, dict):
        if _CLEAN_KEYS.get():
            return {_clean(k, secrets, patterns): _clean(v, secrets, patterns) for k, v in value.items()}
        return {k: _clean(v, secrets, patterns) for k, v in value.items()}
    if isinstance(value, (list, tuple)):
        return [_clean(v, secrets, patterns) for v in value]
    if isinstance(value, str):
        labels = _LABEL_MAP.get()
        if labels is not None and value in labels:
            return labels[value]
        return _clean_text(value, secrets, patterns)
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
    secrets = [str(cfg.dsn)] if cfg.dsn else []
    with _path_scope(cfg):
        clean_meta = _clean(meta, secrets)
        clean_meta["view"] = meta["view"]
        clean_meta["store"] = meta["store"]
        patterns = _PATH_CONTEXT.get()
        with _label_scope(_build_label_map(made.data, secrets, patterns)):
            clean_data = _clean(made.data, secrets)
        html = page.render(clean_meta, clean_data)
    summary = (
        f"export: {view} snapshot: {made.left_out} session{'' if made.left_out == 1 else 's'} left out "
        f"(project opted out); session text {'included' if opts.with_text else 'left out'}"
    )
    return Snapshot(html, summary)
