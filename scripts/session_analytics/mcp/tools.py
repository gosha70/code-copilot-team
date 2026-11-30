# session_analytics.mcp.tools — MCP tool implementations (DB-backed).
#
# Plain functions over the relational store, returning JSON-ready dicts. Kept
# free of the MCP SDK so they are unit-testable directly; server.py wires them
# to the protocol.

from __future__ import annotations

import json
import math
from datetime import datetime
from pathlib import Path

from typing import Any, Optional

from .. import constants as C
from ..config import NoiseConfig, load_config
from ..feedback import current_feedback, fold_by_target
from ..relational.db import Database
from ..session_filter import keep_clause, noise_clause

_SESSION_COLS = (
    "id, copilot, session_id, project_path, model, developer_id, phase, "
    "turn_count, tool_call_count, error_count, started_at, ended_at, "
    "duration_seconds, "
    # #371 A4: the harness stamp; all NULL = unstamped.
    "cli_version, cct_version, cct_sha, instructions_digest, providers_digest, harness_mixed"
)
# E5: session cost = Σ its turns' cost_usd (query-time rollup, not a
# materialized column — see D-outcome in
# specs/session-analytics-cost-tracking/plan.md). NULL when no turn in the
# session has a priced model.
_COST_ROLLUP_SQL = (
    "(SELECT SUM(t.cost_usd) FROM copilot_turn t "
    "WHERE t.session_id = copilot_session.id) AS cost_usd"
)
#: The three tags the Sessions grid shows as icons. The two hand-set
#: ones read session_flag; "analyzed" counts the analysis kinds that
#: produced a parsed result, so the icon can say "2 of 3".
_FLAG_EXPR = (
    "(SELECT COUNT(*) FROM " + C.TBL_SESSION_FLAG + " f "
    "WHERE f.session_ref = copilot_session.id AND f.flag = '{flag}')"
)
_FAVORITE_EXPR = _FLAG_EXPR.format(flag=C.FLAG_FAVORITE)
_TODO_EXPR = _FLAG_EXPR.format(flag=C.FLAG_TODO)
_ANALYZED_EXPR = (
    "(SELECT COUNT(DISTINCT a.kind) FROM " + C.TBL_SESSION_ANALYSIS + " a "
    "WHERE a.session_ref = copilot_session.id AND a.parse_status = 'ok')"
)
_TAG_SELECT_COLS = (
    f"{_FAVORITE_EXPR} AS favorite, {_TODO_EXPR} AS todo, {_ANALYZED_EXPR} AS analyzed_kinds"
)
#: Pricing coverage, with the dashboard's rule: a turn is priceable when
#: it has a model, priced when cost_usd is set. A session's cost is the
#: priced subtotal, so a reader must be told when that is not all of it.
_COST_COVERAGE_COLS = (
    "(SELECT COUNT(t.cost_usd) FROM copilot_turn t WHERE t.session_id = copilot_session.id) AS priced_turns, "
    "(SELECT COUNT(*) FROM copilot_turn t WHERE t.session_id = copilot_session.id "
    "AND t.model IS NOT NULL AND t.model <> '') AS priceable_turns"
)
_SESSION_SELECT_COLS = f"{_SESSION_COLS}, {_COST_ROLLUP_SQL}, {_TAG_SELECT_COLS}, {_COST_COVERAGE_COLS}"


def _idle_cutoff(override: Optional[int] = None) -> int:
    return int(override) if override is not None else int(load_config().idle_cutoff_seconds)


def _active_value(column: str, cutoff: int) -> str:
    return (
        f"(SELECT a.{column} FROM {C.TBL_SESSION_ACTIVITY} a "
        f"WHERE a.session_id = copilot_session.id AND a.idle_cutoff_seconds = {int(cutoff)})"
    )


def _session_select_cols(cutoff: int) -> str:
    return (
        f"{_SESSION_SELECT_COLS}, {_active_value('active_seconds', cutoff)} AS active_seconds, "
        f"{_active_value('idle_cutoff_seconds', cutoff)} AS active_cutoff_seconds"
    )

#: Columns the sessions list can be ordered by — the CLOSED map from the
#: API's `sort` value to SQL, so a caller never names a column directly.
#: `cost_usd` is the rollup alias, so it sorts what the page shows.
#: Values are full SQL expressions, not output aliases: Postgres allows
#: an alias in ORDER BY only bare, and the NULLS-last wrapper needs an
#: expression on both dialects.
SESSION_SORT_COLUMNS: dict[str, str] = {
    "id": "id",
    "started_at": "started_at",
    "copilot": "copilot",
    "project_path": "project_path",
    "model": "model",
    "turn_count": "turn_count",
    "tool_call_count": "tool_call_count",
    "error_count": "error_count",
    "cost_usd": _COST_ROLLUP_SQL.split(" AS ")[0],
    "duration_seconds": "duration_seconds",
    "active_seconds": "active_seconds",
    "favorite": _FAVORITE_EXPR,
    "todo": _TODO_EXPR,
    "analyzed": _ANALYZED_EXPR,
}
SESSION_SORT_DEFAULT = "started_at"
#: The tag filters a session list can apply IN SQL, so "the favourites"
#: is a WHERE, not a scan of the first page. Same expressions the grid
#: sorts by.
SESSION_TAG_FILTERS: dict[str, str] = {
    C.FLAG_FAVORITE: f"{_FAVORITE_EXPR} > 0",
    C.FLAG_TODO: f"{_TODO_EXPR} > 0",
    "analyzed": f"{_ANALYZED_EXPR} > 0",
}


class UnknownSortError(ValueError):
    """The requested sort column is not one the list can order by."""


class UnknownTagError(ValueError):
    """The requested tag is not one a session can carry."""


def _session_dict(row, *, has_cost: bool = True) -> dict[str, Any]:
    """``has_cost`` = the row came from _session_select_cols (cost rollup,
    the three tags, active time at the configured cutoff); False = the bare
    _SESSION_COLS."""
    keys = [c.strip() for c in _SESSION_COLS.split(",")]
    if has_cost:
        keys = keys + [
            "cost_usd", "favorite", "todo", "analyzed_kinds", "priced_turns", "priceable_turns",
            "active_seconds", "active_cutoff_seconds",
        ]
    d = dict(zip(keys, row))
    if d.get("active_seconds") is not None:
        d["active_seconds"] = float(d["active_seconds"])
    if d.get("cost_usd") is not None:
        d["cost_usd"] = float(d["cost_usd"])
    # SQLite hands a BOOLEAN back as 0/1; NULL stays None (unstamped).
    if d.get(C.HARNESS_KEY_MIXED) is not None:
        d[C.HARNESS_KEY_MIXED] = bool(d[C.HARNESS_KEY_MIXED])
    if has_cost:
        d["tags"] = {
            "favorite": bool(d.pop("favorite")),
            "todo": bool(d.pop("todo")),
            "analyzed_kinds": int(d.pop("analyzed_kinds") or 0),
            "analysis_kinds_total": len(C.ANALYSIS_KINDS),
        }
        priced, priceable = int(d.pop("priced_turns") or 0), int(d.pop("priceable_turns") or 0)
        d["cost_coverage"] = {
            "priced_turns": priced,
            "priceable_turns": priceable,
            "complete": priceable > 0 and priced >= priceable,
        }
    return d


def _now_iso() -> str:
    from datetime import timezone

    return datetime.now(timezone.utc).isoformat()


def set_session_flag(db: Database, session_id: int, flag: str, on: bool) -> dict[str, Any]:
    """Set or clear one hand-set tag; returns the session's tags after.
    Idempotent both ways. Raises ValueError for a flag that is not one a
    person sets (``analyzed`` is derived) or a session that is not there."""
    if flag not in C.SESSION_FLAGS:
        raise ValueError(f"unknown tag {flag!r}; one of: {', '.join(C.SESSION_FLAGS)}")
    if db.query_one("SELECT 1 FROM copilot_session WHERE id = ?", (session_id,)) is None:
        raise ValueError(f"no session {session_id}")
    if on:
        exists = db.query_one(
            f"SELECT 1 FROM {C.TBL_SESSION_FLAG} WHERE session_ref = ? AND flag = ?",
            (session_id, flag),
        )
        if exists is None:
            db.execute(
                f"INSERT INTO {C.TBL_SESSION_FLAG} (session_ref, flag, created_at) VALUES (?, ?, ?)",
                (session_id, flag, _now_iso()),
            )
    else:
        db.execute(
            f"DELETE FROM {C.TBL_SESSION_FLAG} WHERE session_ref = ? AND flag = ?",
            (session_id, flag),
        )
    db.commit()
    row = db.query_one(
        f"SELECT {_TAG_SELECT_COLS} FROM copilot_session WHERE id = ?", (session_id,)
    )
    return {
        "favorite": bool(row[0]), "todo": bool(row[1]),
        "analyzed_kinds": int(row[2] or 0), "analysis_kinds_total": len(C.ANALYSIS_KINDS),
    }


def search_sessions(
    db: Database,
    query: Optional[str] = None,
    *,
    copilot: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    limit: int = 20,
    offset: int = 0,
    noise: Optional[NoiseConfig] = None,
    include_noise: bool = False,
    sort: str = SESSION_SORT_DEFAULT,
    descending: bool = True,
    tag: Optional[str] = None,
    developer: Optional[str] = None,
    model: Optional[str] = None,
    tool: Optional[str] = None,
    min_cost: Optional[float] = None,
    max_cost: Optional[float] = None,
    label: Optional[str] = None,
    harness: Optional[str] = None,
    idle_cutoff_seconds: Optional[int] = None,
) -> list[dict[str, Any]]:
    """Find sessions by keyword (project path / model) + optional filters.

    The filters (#371 A2) combine with AND: ``developer`` and ``model``
    are exact (model case-insensitive); ``tool`` means at least one call
    to it; ``min_cost``/``max_cost`` read the PRICED subtotal, so a session
    with no priced turn has an unknown cost and matches neither bound;
    ``label`` is one of LABEL_BOOL_NAMES, true on at least one turn under
    the packaged rubric; ``date_to`` names a whole day, inclusive.

    With ``noise`` given and ``include_noise`` False, probe/temp-dir/too-
    short sessions are left out (see session_filter). Use
    ``count_noise_sessions`` with the same filters to say how many.
    ``sort`` is one of SESSION_SORT_COLUMNS (the Sessions grid's column
    headers); the limit applies AFTER ordering, so "top 50 by errors"
    is what a sort by errors returns. ``offset`` skips that many rows of
    the same ordering; ``count_sessions`` says how many there are in all.
    ``idle_cutoff_seconds`` is the cutoff whose stored active time is read;
    the caller resolves it once, and None reads the configured one.
    """
    column = SESSION_SORT_COLUMNS.get(sort)
    if column is None:
        raise UnknownSortError(
            f"cannot sort sessions by {sort!r}; one of: {', '.join(SESSION_SORT_COLUMNS)}"
        )
    cutoff = _idle_cutoff(idle_cutoff_seconds)
    if sort == "active_seconds":
        column = _active_value("active_seconds", cutoff)
    where, params = _session_filters(
        query, copilot, date_from, date_to,
        tag=tag, developer=developer, model=model, tool=tool,
        min_cost=min_cost, max_cost=max_cost, label=label, harness=harness,
    )
    if noise is not None and not include_noise:
        keep_sql, keep_params = keep_clause(noise, "copilot_session")
        where.append(keep_sql)
        params += list(keep_params)
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    # NULLs (an unpriced cost, a missing model) sort last either way;
    # started_at breaks ties so the order is stable between polls.
    direction = "DESC" if descending else "ASC"
    rows = db.query(
        f"SELECT {_session_select_cols(cutoff)} FROM copilot_session{where_sql} "
        f"ORDER BY ({column} IS NULL), {column} {direction}, started_at DESC, id DESC "
        f"LIMIT {int(limit)} OFFSET {max(0, int(offset))}",
        tuple(params),
    )
    return [_session_dict(r) for r in rows]


def count_sessions(
    db: Database,
    query: Optional[str] = None,
    *,
    noise: Optional[NoiseConfig] = None,
    include_noise: bool = False,
    copilot: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    tag: Optional[str] = None,
    developer: Optional[str] = None,
    model: Optional[str] = None,
    tool: Optional[str] = None,
    min_cost: Optional[float] = None,
    max_cost: Optional[float] = None,
    label: Optional[str] = None,
    harness: Optional[str] = None,
) -> int:
    """How many sessions ``search_sessions`` would list with no limit —
    the total behind the Sessions page's "showing n of m". Takes every
    filter and the same noise choice, or the number stops describing the
    list."""
    where, params = _session_filters(
        query, copilot, date_from, date_to,
        tag=tag, developer=developer, model=model, tool=tool,
        min_cost=min_cost, max_cost=max_cost, label=label, harness=harness,
    )
    if noise is not None and not include_noise:
        keep_sql, keep_params = keep_clause(noise, "copilot_session")
        where.append(keep_sql)
        params += list(keep_params)
    where_sql = (" WHERE " + " AND ".join(where)) if where else ""
    row = db.query_one(
        f"SELECT COUNT(*) FROM copilot_session{where_sql}", tuple(params),
    )
    return int((row or (0,))[0] or 0)


def count_noise_sessions(
    db: Database,
    noise: NoiseConfig,
    query: Optional[str] = None,
    *,
    copilot: Optional[str] = None,
    date_from: Optional[str] = None,
    date_to: Optional[str] = None,
    tag: Optional[str] = None,
    developer: Optional[str] = None,
    model: Optional[str] = None,
    tool: Optional[str] = None,
    min_cost: Optional[float] = None,
    max_cost: Optional[float] = None,
    label: Optional[str] = None,
    harness: Optional[str] = None,
) -> int:
    """How many sessions the same filters would list if noise were shown —
    the number behind the Sessions page's "Show excluded (n)". Takes every
    filter the list takes, or the number stops describing the list."""
    where, params = _session_filters(
        query, copilot, date_from, date_to,
        tag=tag, developer=developer, model=model, tool=tool,
        min_cost=min_cost, max_cost=max_cost, label=label, harness=harness,
    )
    noise_sql, noise_params = noise_clause(noise, "copilot_session")
    where.append(noise_sql)
    params += list(noise_params)
    row = db.query_one(
        f"SELECT COUNT(*) FROM copilot_session WHERE {' AND '.join(where)}",
        tuple(params),
    )
    return int((row or (0,))[0] or 0)


class UnknownHarnessError(ValueError):
    """A harness filter outside the closed dimension set (#371 A4b)."""


class UnknownLabelError(ValueError):
    """The requested label is not one the packaged rubric produces."""


class InvalidDateError(ValueError):
    """A date filter that is neither a day (YYYY-MM-DD) nor an ISO-8601
    timestamp. Refused, like an unknown tag or label, rather than compared
    as text and silently filtering everything or nothing."""


# The priced subtotal, as _SESSION_SELECT_COLS computes it: NULL when no
# turn of the session carries a price, which is "unknown", never zero.
_PRICED_COST_SQL = (
    "(SELECT SUM(t.cost_usd) FROM copilot_turn t WHERE t.session_id = copilot_session.id)"
)


#: A session carries no harness stamp at all: every fact NULL. The same
#: rule the Studio's isUnstamped() applies, written once here (#371 A4b).
_HARNESS_NO_FACTS_SQL = " AND ".join(f"{f} IS NULL" for f in C.HARNESS_FACTS)
#: "not a mixed session", in SQL both dialects accept. NOT `= 0`:
#: harness_mixed is BOOLEAN, and PostgreSQL refuses `boolean = integer`
#: ("operator does not exist"), which would have failed every sessions
#: list on a Postgres store because the facets run on every request.
#: `IS NOT TRUE` also covers NULL, which is what an unstamped row has.
_HARNESS_NOT_MIXED_SQL = f"{C.HARNESS_KEY_MIXED} IS NOT TRUE"


def harness_clause(value: str) -> tuple[str, list[Any]]:
    """SQL for one ``harness`` filter value (#371 A4b): ``mixed``,
    ``unstamped``, or ``<dimension>:<value>`` where the dimension is one
    of ``C.HARNESS_DIMENSIONS``. The dimension names a COLUMN, so it is
    matched against the closed set and never interpolated from a caller;
    the value is always a parameter. Raises UnknownHarnessError."""
    # MIXED FIRST, and every other group excludes it: a session whose
    # harness changed mid-run belongs to that group and no other, even
    # when its earliest stamp happens to carry no facts at all. Checking
    # unstamped first let one session answer to both filters.
    if value == C.HARNESS_GROUP_MIXED:
        return f"{C.HARNESS_KEY_MIXED} IS TRUE", []
    if value == C.HARNESS_GROUP_UNSTAMPED:
        return f"({_HARNESS_NO_FACTS_SQL} AND {_HARNESS_NOT_MIXED_SQL})", []
    dimension, sep, wanted = value.partition(":")
    if dimension == C.HARNESS_GROUP_ABSENT:
        # Stamped, but this one dimension was not recorded.
        if wanted not in C.HARNESS_DIMENSIONS:
            raise UnknownHarnessError(
                f"cannot filter sessions by harness {value!r}; "
                f"{C.HARNESS_GROUP_ABSENT}: takes one of: {', '.join(C.HARNESS_DIMENSIONS)}"
            )
        return (
            f"({wanted} IS NULL AND NOT ({_HARNESS_NO_FACTS_SQL}) "
            f"AND {_HARNESS_NOT_MIXED_SQL})",
            [],
        )
    if not sep or dimension not in C.HARNESS_DIMENSIONS:
        raise UnknownHarnessError(
            f"cannot filter sessions by harness {value!r}; expected "
            f"{C.HARNESS_GROUP_MIXED}, {C.HARNESS_GROUP_UNSTAMPED}, "
            f"{C.HARNESS_GROUP_ABSENT}:<dimension>, or <dimension>:<value> "
            f"with a dimension of: {', '.join(C.HARNESS_DIMENSIONS)}"
        )
    if not wanted:
        raise UnknownHarnessError(f"harness {dimension!r} filter needs a value after the colon")
    # A session whose harness changed mid-run belongs to neither version:
    # it is reported under `mixed`, so it is excluded here too.
    return f"({dimension} = ? AND {_HARNESS_NOT_MIXED_SQL})", [wanted]


def _session_filters(
    query: Optional[str], copilot: Optional[str],
    date_from: Optional[str], date_to: Optional[str],
    *,
    tag: Optional[str] = None,
    developer: Optional[str] = None,
    model: Optional[str] = None,
    tool: Optional[str] = None,
    min_cost: Optional[float] = None,
    max_cost: Optional[float] = None,
    label: Optional[str] = None,
    harness: Optional[str] = None,
) -> tuple[list[str], list[Any]]:
    where: list[str] = []
    params: list[Any] = []
    if query:
        where.append("(project_path LIKE ? OR model LIKE ?)")
        params += [f"%{query}%", f"%{query}%"]
    if copilot:
        where.append("copilot = ?")
        params.append(copilot)
    if date_from:
        where.append("started_at >= ?")
        params.append(_valid_date(date_from, "date_from"))
    if date_to:
        # A day means the whole day: "to 2026-09-22" includes a session
        # started at 23:59 that day, so the bound is "before the next day".
        # A full timestamp is used as given.
        bound = _valid_date(date_to, "date_to")
        where.append("started_at < ?")
        params.append(_day_after(bound) if len(bound) == 10 else bound)
    if tag:
        tag_sql = SESSION_TAG_FILTERS.get(tag)
        if tag_sql is None:
            raise UnknownTagError(
                f"cannot filter sessions by tag {tag!r}; one of: {', '.join(SESSION_TAG_FILTERS)}"
            )
        where.append(tag_sql)
    if developer:
        where.append("developer_id = ?")
        params.append(developer)
    if model:
        where.append("LOWER(model) = LOWER(?)")
        params.append(model)
    if tool:
        where.append(
            "EXISTS (SELECT 1 FROM copilot_tool_call tc JOIN copilot_turn tt ON tt.id = tc.turn_id "
            "WHERE tt.session_id = copilot_session.id AND tc.tool_name = ?)"
        )
        params.append(tool)
    if min_cost is not None:
        where.append(f"{_PRICED_COST_SQL} >= ?")
        params.append(float(min_cost))
    if max_cost is not None:
        where.append(f"{_PRICED_COST_SQL} <= ?")
        params.append(float(max_cost))
    if label:
        if label not in C.LABEL_BOOL_NAMES:
            raise UnknownLabelError(
                f"cannot filter sessions by label {label!r}; one of: {', '.join(C.LABEL_BOOL_NAMES)}"
            )
        # The packaged rubric marked it true on at least one turn. The
        # column name comes from the allowlist above, never from the caller;
        # the rubric name is the packaged rubric's own (heuristic-v1), the
        # value its rows are stored under, not a configuration key.
        from ..judge.rubric import load_rubric

        where.append(
            f"EXISTS (SELECT 1 FROM {C.TBL_HEURISTIC_LABEL} hl JOIN copilot_turn lt ON lt.id = hl.turn_id "
            f"WHERE lt.session_id = copilot_session.id AND hl.rubric_name = ? AND hl.{label} = ?)"
        )
        params += [load_rubric().name, True]
    if harness:
        clause, harness_params = harness_clause(harness)
        where.append(clause)
        params += harness_params
    return where, params


def _valid_date(value: str, name: str) -> str:
    """A day (YYYY-MM-DD) as given, or an ISO-8601 timestamp normalised to
    the stored form (UTC, milliseconds, Z); InvalidDateError otherwise.
    Timestamps compare as text in the store, and "…:00Z" sorts AFTER
    "…:00.000Z" ('.' < 'Z'), so a filter must carry the same shape as the
    rows or a session at the boundary second goes missing."""
    from datetime import date, datetime, timezone

    try:
        if len(value) == 10:
            date.fromisoformat(value)
            return value
        dt = datetime.fromisoformat(value.replace("Z", "+00:00"))
    except ValueError:
        raise InvalidDateError(
            f"{name} must be a day (YYYY-MM-DD) or an ISO-8601 timestamp, not {value!r}"
        ) from None
    if dt.tzinfo is not None:
        dt = dt.astimezone(timezone.utc)
    return dt.strftime("%Y-%m-%dT%H:%M:%S.") + f"{dt.microsecond // 1000:03d}Z"


def _day_after(day: str) -> str:
    """'2026-09-22' → '2026-09-23'. The caller has validated the day."""
    from datetime import date, timedelta

    return (date.fromisoformat(day) + timedelta(days=1)).isoformat()


def session_facets(
    db: Database, *, noise: Optional[NoiseConfig] = None, include_noise: bool = False
) -> dict[str, list[str]]:
    """The values the sessions list's filters can take (#371 A2): the
    developers, models and tools present, over the same population the
    list shows (the noise policy applied unless include_noise), blanks
    left out. Three small DISTINCT queries."""
    keep_sql, keep_params = (
        keep_clause(noise, "copilot_session")
        if noise is not None and not include_noise
        else ("1=1", ())
    )
    params = tuple(keep_params)
    def col(sql: str) -> list[str]:
        return [str(r[0]) for r in db.query(sql, params) if r[0] not in (None, "")]
    return {
        "developers": col(
            f"SELECT DISTINCT developer_id FROM copilot_session WHERE {keep_sql} ORDER BY developer_id"
        ),
        "models": col(
            f"SELECT DISTINCT model FROM copilot_session WHERE {keep_sql} ORDER BY model"
        ),
        "tools": col(
            "SELECT DISTINCT tc.tool_name FROM copilot_tool_call tc "
            "JOIN copilot_turn t ON t.id = tc.turn_id "
            f"JOIN copilot_session ON copilot_session.id = t.session_id WHERE {keep_sql} "
            "ORDER BY tc.tool_name"
        ),
        "labels": list(C.LABEL_BOOL_NAMES),
        # #371 A4b: every dimension the compare can group by, with the
        # values actually present, so each panel row links to exactly its
        # sessions. The column names come from the closed set, never a
        # caller. Mixed and unstamped are counted, not listed as values.
        "harness": {
            dimension: col(
                f"SELECT DISTINCT {dimension} FROM copilot_session WHERE {keep_sql} "
                f"AND {dimension} IS NOT NULL "
                # A value carried only by sessions whose harness changed
                # mid-run is not offered: the filter reports those under
                # `mixed`, so offering it would mean a dropdown entry that
                # returns nothing.
                f"AND {_HARNESS_NOT_MIXED_SQL} "
                f"ORDER BY {dimension}"
            )
            for dimension in C.HARNESS_DIMENSIONS
        },
    }


def archived_modes(db: Database, session_id: int) -> dict[int, Optional[str]]:
    """{sequence_num: redaction_mode} of a session's archived transcript
    rows. The outbound floor judges archived text by its row's own mode,
    which `ingest --full` does not rewrite (only `archive --full` does)."""
    return {
        int(seq): mode
        for seq, mode in db.query(
            f"SELECT sequence_num, redaction_mode FROM {C.TBL_TRACE_DOCUMENT} "
            "WHERE session_ref = ? AND source_kind = ?",
            (session_id, C.SOURCE_KIND_COPILOT_TRANSCRIPT),
        )
    }


def get_session_details(
    db: Database, session_id: int, idle_cutoff_seconds: Optional[int] = None
) -> dict[str, Any]:
    """Full turn/tool/error breakdown for one session. ``idle_cutoff_seconds``
    is the cutoff whose stored active time is read (None: the configured one)."""
    cutoff = _idle_cutoff(idle_cutoff_seconds)
    srow = db.query_one(
        f"SELECT {_session_select_cols(cutoff)} FROM copilot_session WHERE id = ?", (session_id,)
    )
    if srow is None:
        return {"error": f"session {session_id} not found"}
    session = _session_dict(srow)
    activity = db.query_one(
        f"SELECT gaps_measured, gaps_unstamped, gaps_negative FROM {C.TBL_SESSION_ACTIVITY} "
        "WHERE session_id = ? AND idle_cutoff_seconds = ?",
        (session_id, cutoff),
    )
    session["active_gaps_measured"] = int(activity[0]) if activity else None
    session["active_gaps_unstamped"] = int(activity[1]) if activity else None
    session["active_gaps_negative"] = int(activity[2]) if activity else None

    turns = db.query(
        f"""
        SELECT t.sequence_num, t.role, t.content_preview, t.has_tool_use,
               t.slash_command, h.sentiment, h.interaction_quality,
               h.user_corrects_agent, h.rework_detected, t.timestamp,
               td.content, t.id, t.uuid, t.parent_uuid, t.is_sidechain
        FROM copilot_turn t
        LEFT JOIN heuristic_label h
          ON h.id = (SELECT h2.id FROM heuristic_label h2
                     WHERE h2.turn_id = t.id
                     ORDER BY h2.rubric_name LIMIT 1)
        LEFT JOIN {C.TBL_TRACE_DOCUMENT} td
          ON td.session_ref = t.session_id
         AND td.sequence_num = t.sequence_num
         AND td.source_kind = ?
        WHERE t.session_id = ? ORDER BY t.sequence_num
        """,
        (C.SOURCE_KIND_COPILOT_TRANSCRIPT, session_id),
    )
    session["turns"] = [
        {
            "sequence_num": r[0], "role": r[1], "content_preview": r[2],
            "has_tool_use": bool(r[3]), "slash_command": r[4],
            "sentiment": r[5], "interaction_quality": r[6],
            "user_corrects_agent": _b(r[7]), "rework_detected": _b(r[8]),
            "timestamp": r[9],
            # Full archived text when the project opted into trace_archive;
            # None (not "") when there is no archive row, so the page can
            # say WHY there is no text rather than print "(no content)".
            "content": r[10],
            "archived": r[10] is not None,
            "is_sidechain": bool(r[14]),
            # Filled below, once every turn's uuid is known.
            "parent_sequence": None,
            "tool_calls": [],
            "feedback": [],
        }
        for r in turns
    ]
    _attach_latency(session)
    _attach_trace(db, session, [(r[11], r[12], r[13]) for r in turns])
    _attach_feedback(db, session)
    session["tool_usage"] = [
        {"tool": r[0], "count": int(r[1])}
        for r in db.query(
            """
            SELECT tc.tool_name, COUNT(*) FROM copilot_tool_call tc
            JOIN copilot_turn t ON t.id = tc.turn_id
            WHERE t.session_id = ? GROUP BY tc.tool_name ORDER BY COUNT(*) DESC
            """,
            (session_id,),
        )
    ]
    session["errors"] = [
        {"error_type": r[0], "tool_name": r[1], "message": r[2]}
        for r in db.query(
            "SELECT error_type, tool_name, error_message FROM copilot_error "
            "WHERE session_id = ? LIMIT 50",
            (session_id,),
        )
    ]
    return session


def analyze_patterns(
    db: Database,
    *,
    workspace: Optional[str] = None,
    tool: Optional[str] = None,
    error_type: Optional[str] = None,
    noise: Optional[NoiseConfig] = None,
    outbound_filter: tuple[str, tuple] = ("1=1", ()),
) -> dict[str, Any]:
    """Aggregate pattern analysis across sessions. With ``noise`` given,
    probe and temp-dir sessions are left out, as on every page.
    ``outbound_filter`` is the #457 floor's project filter for callers whose
    answer leaves the machine (Ask, MCP): a ``workspace`` filter must not
    narrow the aggregate to an opted-out project."""
    session_filter = f" AND {outbound_filter[0]}"
    sparams: list[Any] = list(outbound_filter[1])
    if workspace:
        session_filter += " AND s.project_path LIKE ?"
        sparams.append(f"%{workspace}%")
    if noise is not None:
        keep_sql, keep_params = keep_clause(noise, "s")
        session_filter += f" AND {keep_sql}"
        sparams += list(keep_params)

    tool_where = ""
    tparams = list(sparams)
    if tool:
        tool_where = " AND tc.tool_name = ?"
        tparams.append(tool)
    tool_rows = db.query(
        f"""
        SELECT tc.tool_name, COUNT(*) AS n,
               SUM(CASE WHEN tr.is_error THEN 1 ELSE 0 END) AS errs
        FROM copilot_tool_call tc
        JOIN copilot_turn t ON t.id = tc.turn_id
        JOIN copilot_session s ON s.id = t.session_id
        LEFT JOIN copilot_tool_result tr ON tr.tool_call_id = tc.id
        WHERE 1=1{session_filter}{tool_where}
        GROUP BY tc.tool_name ORDER BY errs DESC, n DESC LIMIT 50
        """,
        tuple(tparams),
    )

    err_where = ""
    eparams = list(sparams)
    if error_type:
        err_where = " AND e.error_type LIKE ?"
        eparams.append(f"%{error_type}%")
    error_rows = db.query(
        f"""
        SELECT e.tool_name, e.error_type, COUNT(*) AS n
        FROM copilot_error e
        JOIN copilot_session s ON s.id = e.session_id
        WHERE 1=1{session_filter}{err_where}
        GROUP BY e.tool_name, e.error_type ORDER BY n DESC LIMIT 50
        """,
        tuple(eparams),
    )

    return {
        "tools": [
            {"tool": r[0], "invocations": int(r[1]), "errors": int(r[2] or 0)}
            for r in tool_rows
        ],
        "errors": [
            {"tool": r[0], "error_type": r[1], "count": int(r[2])}
            for r in error_rows
        ],
    }


def compare_approaches(db: Database, task_description: str, *, limit: int = 10) -> list[dict[str, Any]]:
    """Find past sessions resembling a task and report their KPIs.

    Keyword match over project_path + first user turn; outcomes come from
    session_kpi when present. For EMBEDDING-based session-to-session
    similarity see ``similar_sessions`` (#287) — this tool's keyword
    output shape is unchanged and carries no ``basis`` field.
    """
    terms = [t for t in (task_description or "").lower().split() if len(t) > 3][:6]
    # compare_approaches ranks by task-term match and never reads cost, so
    # select without the per-row correlated cost rollup (avoids 500 needless
    # subqueries).
    rows = db.query(
        f"""
        SELECT {_SESSION_COLS} FROM copilot_session
        ORDER BY started_at DESC LIMIT 500
        """
    )
    scored = []
    for r in rows:
        s = _session_dict(r, has_cost=False)
        hay = (s.get("project_path") or "").lower()
        score = sum(1 for t in terms if t in hay)
        if score:
            kpi = db.query_one(
                "SELECT correction_rate, rework_rate, avg_interaction_quality "
                "FROM session_kpi WHERE session_id = ? LIMIT 1",
                (s["id"],),
            )
            if kpi:
                s["kpi"] = {
                    "correction_rate": kpi[0],
                    "rework_rate": kpi[1],
                    "avg_interaction_quality": kpi[2],
                }
            s["match_score"] = score
            scored.append(s)
    scored.sort(key=lambda x: x["match_score"], reverse=True)
    return scored[:limit]


def similar_sessions(
    db: Database, kuzu_path: str, session_id: int, *, limit: int = 10,
) -> dict[str, Any]:
    """Stored-edge similarity neighbors for one session (#287 T3, FR-F).

    READ-ONLY over the graph, and NON-CREATING: the path is checked
    before any connect, because ``GraphDatabase.connect`` mkdirs and
    opens create-capable — an MCP read must never create the store it
    reads (that is ``graph``'s job).

    AN EMPTY NEIGHBOR LIST IS A HEALTHY ANSWER: a singleton space or
    all-below-threshold scores legitimately produce no edges, and with
    no pass metadata this tool cannot know whether the pass ran — so
    it never prescribes one. Remedial guidance is reserved for
    prerequisites it INDEPENDENTLY establishes: the session has no
    validated envelope (relational read), the graph store is absent or
    uninitialized, or the session has no graph node. Scores are a
    SNAPSHOT of the last completed `similar` pass.
    """
    from ..embedding.contracts import validate_envelope

    row = db.query_one(
        "SELECT copilot, session_id, session_embedding, project_path "
        "FROM copilot_session WHERE id = ?", (session_id,))
    if row is None:
        return {"error": f"session {session_id} not found"}
    copilot, native_id, stored, src_project = row

    # prerequisite 1, independently established from the relational
    # store: a validated envelope.
    # MISSING and INVALID are different failures with different
    # recoveries (T3 review): an ordinary `embed` pass deliberately
    # skips existing envelopes, so it cannot repair an invalid
    # non-null one — that takes an explicit targeted overwrite.
    if stored is None:
        return {
            "error": f"session {session_id} has no embedding envelope",
            "prerequisite": "embedding",
            "guidance": "run './scripts/session-analytics embed' first",
        }
    try:
        env = json.loads(stored)
    except (json.JSONDecodeError, TypeError):
        env = None
    envelope_err = (
        "unparseable embedding envelope" if env is None
        else validate_envelope(env))
    if envelope_err is not None:
        return {
            "error": f"session {session_id} has an INVALID embedding "
                     f"envelope ({envelope_err})",
            "prerequisite": "embedding",
            "guidance": (
                f"an ordinary embed pass skips existing envelopes; "
                f"replace this one explicitly with "
                f"'./scripts/session-analytics embed --overwrite "
                f"--session-id {session_id}'"),
        }

    # prerequisite 2: the graph store — absent is checked BEFORE any
    # connect (zero filesystem creation from this read path).
    if not kuzu_path or not Path(kuzu_path).exists():
        return {
            "error": f"graph database absent at {kuzu_path or '(unset)'}",
            "prerequisite": "graph",
            "guidance": "run './scripts/session-analytics graph' first",
        }

    from ..embedding.similar_runner import KuzuEdgeStore
    from ..graph.schema import GraphDatabase

    session_key = f"{copilot}:{native_id}"
    # READ-ONLY, NON-CREATING at the database open itself (T3 review):
    # the exists() precheck alone is a TOCTOU — a path that disappears
    # between check and open must be refused, never recreated. Captured
    # on kuzu 0.11.3: read_only=True raises on an absent database
    # without touching the filesystem.
    try:
        gdb = GraphDatabase.connect_read_only(kuzu_path)
    except RuntimeError:
        return {
            "error": f"graph database absent or unopenable at {kuzu_path}",
            "prerequisite": "graph",
            "guidance": "run './scripts/session-analytics graph' first",
        }
    try:
        store = KuzuEdgeStore(gdb)
        if not store.graph_ready():
            return {
                "error": "graph store holds no Session table",
                "prerequisite": "graph",
                "guidance": "run './scripts/session-analytics graph' first",
            }
        if not store.node_exists(session_key):
            return {
                "error": f"session {session_id} has no graph node",
                "prerequisite": "graph",
                "guidance": "run './scripts/session-analytics graph' to "
                            "sync the graph, then 'similar'",
            }
        res = gdb.execute(
            "MATCH (a:Session {session_key: $k})-[r:SIMILAR_TO]->(b:Session) "
            "RETURN b.session_key, r.score", {"k": session_key})
        pairs = []
        while res.has_next():
            dst, score = res.get_next()
            pairs.append((str(dst), float(score)))
    finally:
        gdb.close()

    pairs.sort(key=lambda p: (-p[1], p[0]))
    # What the SOURCE session used — so each neighbour can say why it is
    # similar in words a person can check (shared tools, shared errors),
    # not only a cosine score.
    src_tools = _session_tool_names(db, session_id)
    src_errors = _session_error_types(db, session_id)
    src_files = _session_file_names(db, session_id)
    prevalence = _tool_prevalence(db)
    neighbors = []
    for dst_key, score in pairs[:limit]:
        dst_copilot, _, dst_native = dst_key.partition(":")
        info = db.query_one(
            f"SELECT id, project_path, started_at, model, turn_count, error_count, {_TAG_SELECT_COLS} "
            "FROM copilot_session WHERE copilot = ? AND session_id = ?",
            (dst_copilot, dst_native))
        # EXISTING KPIs ride along with their rubric identity (spec
        # scenario 1); honest absence — kpi is null when no row exists,
        # and nothing is computed here.
        kpi = None
        if info:
            krow = db.query_one(
                "SELECT rubric_name, correction_rate, rework_rate, "
                "avg_interaction_quality FROM session_kpi "
                "WHERE session_id = ? LIMIT 1", (info[0],))
            if krow:
                kpi = {
                    "rubric_name": krow[0],
                    "correction_rate": krow[1],
                    "rework_rate": krow[2],
                    "avg_interaction_quality": krow[3],
                }
        shared = None
        if info:
            shared_tools = src_tools & _session_tool_names(db, info[0])
            shared = {
                # Rarest first: a tool most sessions use says little
                # about why THESE two are alike; one few sessions use
                # says a lot. `common_tools` says how many of the shared
                # ones were the everyday kind, so the reason can say so.
                "tools": sorted(
                    (t for t in shared_tools if prevalence.get(t, 0.0) < COMMON_TOOL_SHARE),
                    key=lambda t: (prevalence.get(t, 0.0), t),
                )[:8],
                "common_tools": sum(1 for t in shared_tools if prevalence.get(t, 0.0) >= COMMON_TOOL_SHARE),
                "error_types": sorted(src_errors & _session_error_types(db, info[0]))[:5],
                "files": sorted(src_files & _session_file_names(db, info[0]))[:5],
                "same_project": bool(src_project and info[1] == src_project),
            }
        neighbors.append({
            "session_key": dst_key,
            "id": info[0] if info else None,
            "project_path": info[1] if info else None,
            "started_at": info[2] if info else None,
            "model": info[3] if info else None,
            "turn_count": int(info[4]) if info else None,
            "error_count": int(info[5]) if info else None,
            "tags": {
                "favorite": bool(info[6]), "todo": bool(info[7]),
                "analyzed_kinds": int(info[8] or 0), "analysis_kinds_total": len(C.ANALYSIS_KINDS),
            } if info else None,
            "score": score,
            "basis": "embedding",
            "kpi": kpi,
            "shared": shared,
        })
    # neighbors == [] is HEALTHY here: every prerequisite held, the
    # stored snapshot simply contains no edges for this session.
    return {
        "session_id": session_id,
        "basis": "embedding",
        "scores_are": "a snapshot of the last completed 'similar' pass",
        "neighbors": neighbors,
    }


def _session_tool_names(db: Database, session_id: int) -> set[str]:
    return {
        r[0] for r in db.query(
            "SELECT DISTINCT c.tool_name FROM copilot_tool_call c "
            "JOIN copilot_turn t ON t.id = c.turn_id WHERE t.session_id = ?", (session_id,))
        if r[0]
    }


#: A tool used by at least this share of sessions is "the usual kind":
#: shared by almost any two sessions, so not a reason they are alike.
COMMON_TOOL_SHARE = 0.5


def _tool_prevalence(db: Database) -> dict[str, float]:
    """tool → share of TOOL-USING sessions that used it. Sessions with
    no tool calls (probe runs, two-turn chats) are left out of the
    denominator, or every tool would look rare."""
    total = db.query_one(
        "SELECT COUNT(DISTINCT t.session_id) FROM copilot_tool_call c "
        "JOIN copilot_turn t ON t.id = c.turn_id"
    )
    n = int((total or (0,))[0] or 0)
    if n == 0:
        return {}
    rows = db.query(
        "SELECT c.tool_name, COUNT(DISTINCT t.session_id) FROM copilot_tool_call c "
        "JOIN copilot_turn t ON t.id = c.turn_id GROUP BY c.tool_name"
    )
    return {r[0]: int(r[1]) / n for r in rows if r[0]}


def _session_error_types(db: Database, session_id: int) -> set[str]:
    """Real error types only: the redaction placeholder is not one."""
    return {
        r[0] for r in db.query(
            "SELECT DISTINCT error_type FROM copilot_error WHERE session_id = ?", (session_id,))
        if r[0] and r[0].lower() not in ("redacted", "unknown")
    }


def _session_file_names(db: Database, session_id: int) -> set[str]:
    """Base names only: two sessions on the same repo touch the same
    files; the full path would also match on the project, which
    `same_project` already says."""
    return {
        r[0].rsplit("/", 1)[-1] for r in db.query(
            "SELECT DISTINCT file_path FROM copilot_file_access WHERE session_id = ?", (session_id,))
        if r[0]
    }


def session_clusters(
    db: Database,
    kuzu_path: str,
    session_id: Optional[int] = None,
    limit: int = 10,
) -> dict[str, Any]:
    """Clusters over the stored SIMILAR_TO snapshot (#289 FR-F).

    With a ``session_id``: that session's cluster, or an honest
    ``"unclustered"`` outcome. Without one: clusters largest first, up
    to ``limit``.

    PREREQUISITE LADDER, consistent with ``similar_sessions`` and
    introducing NO new prerequisite/outcome literal FOR A MISSING
    GRAPH NODE. A relational session that is
    absent from the graph gets that tool's EXISTING
    ``prerequisite: "graph"`` answer with graph-sync guidance and
    "graph node" named in the error — never the word "unclustered",
    which is reserved for a session that IS in the graph and has no
    incident stored edge.

    There is deliberately NO embedding-envelope rung. Clustering reads
    the graph alone (FR-A), so demanding a current envelope would be a
    false prerequisite: a graph member with no edges is honestly
    unclustered, not un-embedded.

    Clusters are reported UNNAMED — no space triple, no per-space
    grouping — and results carry the same provenance notes and
    limitations the CLI reports, from one shared source, so the two
    surfaces cannot drift apart.
    """
    from ..embedding.cluster_reader import (
        BASIS_EMBEDDING,
        INVENTORY_BASIS_TEXT,
        LIMITATIONS_TEXT,
        MEMBERSHIP_BASIS_TEXT,
        KuzuGraphSnapshot,
        run_clusters,
    )
    from ..embedding.similar_runner import GraphNotReadyError
    from ..graph.schema import GraphDatabase

    # A negative page size is INVALID INPUT, refused by name before the
    # graph is touched — never silently reinterpreted as an empty page,
    # which would look like a successful answer. Zero stays valid: it
    # asks for no rows and still reports the honest total.
    # Validated, never COERCED: int(1.5) would silently accept a
    # fractional page size as 1, and bool is an int subclass so True
    # would pass as 1 — both contradict the integer-only contract this
    # very error message promises.
    if isinstance(limit, bool) or not isinstance(limit, int):
        return {"error": f"limit must be an integer, got {limit!r}"}
    if limit < 0:
        return {"error": f"limit must be >= 0, got {limit}"}

    session_key = None
    if session_id is not None:
        row = db.query_one(
            "SELECT copilot, session_id FROM copilot_session WHERE id = ?",
            (session_id,))
        if row is None:
            return {"error": f"session {session_id} not found"}
        session_key = f"{row[0]}:{row[1]}"

    # The graph store — absent is checked BEFORE any connect, so this
    # read path creates nothing.
    if not kuzu_path or not Path(kuzu_path).exists():
        return {
            "error": f"graph database absent at {kuzu_path or '(unset)'}",
            "prerequisite": "graph",
            "guidance": "run './scripts/session-analytics graph' first",
        }
    # The exists() check alone is a TOCTOU: a path that disappears
    # between check and open must be REFUSED, never recreated.
    try:
        gdb = GraphDatabase.connect_read_only(kuzu_path)
    except RuntimeError:
        return {
            "error": f"graph database absent or unopenable at {kuzu_path}",
            "prerequisite": "graph",
            "guidance": "run './scripts/session-analytics graph' first",
        }
    try:
        snapshot = KuzuGraphSnapshot(gdb)
        try:
            report = run_clusters(snapshot)
        except GraphNotReadyError:
            return {
                "error": "graph store holds no Session table",
                "prerequisite": "graph",
                "guidance": "run './scripts/session-analytics graph' first",
            }
    finally:
        gdb.close()

    notes = {
        "basis": BASIS_EMBEDDING,
        "membership_basis": MEMBERSHIP_BASIS_TEXT,
        "inventory_basis": INVENTORY_BASIS_TEXT,
        "limitations": list(LIMITATIONS_TEXT),
    }

    if session_key is None:
        ranked = list(report.clusters)[:limit]
        return {
            "clusters": [c.as_dict() for c in ranked],
            "cluster_count": len(report.clusters),
            "unclustered_sessions": report.unclustered_sessions,
            "graph_sessions": report.graph_sessions,
            **notes,
        }

    # A relational session with no graph node is a GRAPH prerequisite,
    # not an "unclustered" answer (#287 discipline retained). Presence
    # comes from the REPORT, so every classification below describes
    # the one snapshot `run_clusters` already read — re-reading the
    # inventory here could straddle two and answer inconsistently.
    if not report.has_session(session_key):
        return {
            "error": f"session {session_id} has no graph node",
            "prerequisite": "graph",
            "guidance": "run './scripts/session-analytics graph' to "
                        "sync the graph, then 'similar'",
        }
    for cluster in report.clusters:
        if session_key in cluster.members:
            return {
                "session_id": session_id,
                "outcome": "clustered",
                "cluster": cluster.as_dict(),
                **notes,
            }
    # NOT in a cluster. "Unclustered" is decided by FR-B's INCIDENCE
    # rule, not by cluster membership, so the two surfaces agree: a
    # session whose only stored edge is a self-loop HAS an incident
    # edge and is therefore not unclustered, while T1 suppresses its
    # size-one component so it is not clustered either. It is
    # deliberately neither, and `outcome` is null rather than a third
    # literal. #287's producer cannot create that shape; a hand-built
    # or future edge set can.
    unclustered = report.is_unclustered(session_key)
    return {
        "session_id": session_id,
        "outcome": "unclustered" if unclustered else None,
        "cluster": None,
        **notes,
    }


def _attach_trace(
    db: Database, session: dict[str, Any], turn_keys: list[tuple[Any, Any, Any]]
) -> None:
    """The trace tree (#371 A1): every tool call under its turn, with the
    result that came back (or did not), the files it touched, and the
    time until the result; and each subagent (sidechain) turn pointed at
    its parent turn.

    One query for the whole session (calls, their results, the files they
    touched), LEFT JOINed so a call whose result never arrived — a session
    that ended mid-call — is still listed, with null result fields, rather
    than dropped. The parent link comes from the turns query the page
    already ran. ``duration_seconds`` follows the page's latency rule
    (``turn_latency``): None unless both stamps parse and the clock did
    not run backwards. It is the wall time from the turn that issued the
    call to the record that carried the result; calls issued together in
    one turn share a start, so their durations overlap rather than add.
    """
    turns = session["turns"]
    by_turn_id: dict[Any, dict[str, Any]] = {}
    seq_by_uuid: dict[str, int] = {}
    for turn, (turn_id, uuid, _parent) in zip(turns, turn_keys):
        by_turn_id[turn_id] = turn
        if uuid:
            seq_by_uuid[str(uuid)] = int(turn["sequence_num"])
    # parent_sequence: the turn whose uuid this turn's parent_uuid names,
    # or None (an orphan: its parent was not ingested with this session).
    for turn, (_turn_id, _uuid, parent_uuid) in zip(turns, turn_keys):
        if parent_uuid:
            turn["parent_sequence"] = seq_by_uuid.get(str(parent_uuid))

    # A call touching several files repeats across rows; the fold below
    # keys on the call id, so each call is appended once.
    rows = db.query(
        """
        SELECT tc.turn_id, tc.id, tc.tool_name, tc.tool_name_raw, tc.input_preview,
               tc.sequence_num, r.status, r.is_error, r.output_length,
               r.error_message, r.completed_at, f.file_path, f.access_type, r.id
        FROM copilot_tool_call tc
        JOIN copilot_turn t ON t.id = tc.turn_id
        LEFT JOIN copilot_tool_result r ON r.tool_call_id = tc.id
        LEFT JOIN copilot_file_access f ON f.tool_call_id = tc.id
        WHERE t.session_id = ?
        ORDER BY t.sequence_num, tc.sequence_num, f.id
        """,
        (session["id"],),
    )
    calls_by_id: dict[Any, dict[str, Any]] = {}
    for turn_id, call_id, name, raw, preview, seq, status, is_error, out_len, err, done, path, access, result_id in rows:
        call = calls_by_id.get(call_id)
        if call is None:
            turn = by_turn_id.get(turn_id)
            if turn is None:
                continue
            # A result is a result ROW, whatever its fields hold.
            has_result = result_id is not None
            call = {
                "sequence_num": int(seq),
                "tool_name": name,
                "tool_name_raw": raw,
                "input_preview": preview,
                "has_result": bool(has_result),
                "status": status,
                "is_error": _b(is_error) if has_result else None,
                "output_length": out_len,
                "error_message": err,
                "completed_at": done,
                "duration_seconds": turn_latency(_parse_ts(turn.get("timestamp")), _parse_ts(done)),
                "files": [],
                "feedback": [],
            }
            calls_by_id[call_id] = call
            turn["tool_calls"].append(call)
        if path:
            call["files"].append({"file_path": path, "access_type": access})


def _attach_feedback(db: Database, session: dict[str, Any]) -> None:
    """#371 A3: the session's CURRENT feedback, folded onto the session,
    its turns and their tool calls by sequence number. One query for the
    whole session (feedback.current_feedback); a row whose target is no
    longer in the session (a re-ingest that shortened it) is left out of
    the payload but stays in the store and in GET …/feedback."""
    on_session, on_turn, on_call = fold_by_target(current_feedback(db, session["id"]))
    session["feedback"] = on_session
    for turn in session["turns"]:
        seq = int(turn["sequence_num"])
        turn["feedback"] = on_turn.get(seq, [])
        for call in turn["tool_calls"]:
            call["feedback"] = on_call.get((seq, int(call["sequence_num"])), [])


def _b(v):
    if v is None:
        return None
    return bool(v)


def _attach_latency(session: dict[str, Any]) -> None:
    """Per-turn latency from copilot_turn.timestamp — read side only.

    ``latency_seconds`` on a turn is the gap since the previous turn. The
    session-level summary aggregates ASSISTANT turns only: that gap is the
    agent's response time. A user turn's gap is the person's think time —
    shown per turn, but not a property of the harness.
    """
    prev = None
    assistant: list[tuple[int, float]] = []
    for turn in session["turns"]:
        ts = _parse_ts(turn.get("timestamp"))
        latency = turn_latency(prev, ts)
        # The IMMEDIATE predecessor is what the gap is measured from; a
        # turn without a timestamp makes the next gap unmeasurable, not
        # "since the last measurable turn".
        prev = ts
        turn["latency_seconds"] = latency
        if latency is not None and turn.get("role") == C.ROLE_ASSISTANT:
            assistant.append((int(turn["sequence_num"]), latency))

    if not assistant:
        session["latency"] = None
        return
    values = sorted(v for _, v in assistant)
    slowest = sorted(assistant, key=lambda p: -p[1])[:5]
    session["latency"] = {
        "measured_turns": len(values),
        "p50": _percentile(values, 0.5),
        "p90": _percentile(values, 0.9),
        "max": values[-1],
        "slowest": [{"sequence_num": s, "seconds": v} for s, v in slowest],
    }


def _percentile(sorted_values: list[float], q: float) -> float:
    """Nearest rank, the repository's rule (see predict._percentile):
    ceil(q * n) — for [1..6] the p90 is 6, not 5."""
    if not sorted_values:
        return 0.0
    rank = math.ceil(q * len(sorted_values))
    return sorted_values[min(len(sorted_values) - 1, max(0, rank - 1))]


def turn_latency(prev_ts: Optional[datetime], ts: Optional[datetime]) -> Optional[float]:
    """Seconds from the previous turn to this one; None unless BOTH are
    stamped and the clock did not go backwards. Shared with the session
    analysis so the page and the judge see the same numbers."""
    if ts is None or prev_ts is None:
        return None
    delta = round((ts - prev_ts).total_seconds(), 1)
    return delta if delta >= 0 else None


def _parse_ts(value: Any):
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None
