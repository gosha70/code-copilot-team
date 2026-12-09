# session_analytics.feedback — #371 A3: feedback as a general record.
#
# One row is a named, typed judgement on a session, a turn or a tool
# call, from a person, a judge or a script. The rules a row must obey
# live here ONCE, so the API, a future judge and a script all write the
# same shape:
#
# * the target exists in the session, addressed by sequence numbers
#   (re-ingest reinserts turns and tool calls with fresh ids);
# * the value is typed by the name: an offered name (FEEDBACK_VOCABULARY)
#   takes its one type, a custom name takes any one supported type;
#   `bool` is checked before `int` because a Python bool IS an int;
# * supersession is history, not editing: the superseded row is in the
#   same session, is current, has the same target and name, and is
#   superseded at most once (the table's UNIQUE says so too, for a
#   racing writer); any source may correct any source.
#
# "Current" is computed, never stored: a row no other row's `supersedes`
# names. current_feedback() is ONE query for the whole session, so the
# detail payload folds it onto turns and tool calls without a query per
# turn.

from __future__ import annotations

import importlib
from typing import Any, Optional

from agentic_records.model import (
    ENTITY_AGENT_RECORD,
    ENTITY_ARTIFACT,
    ENTITY_OBSERVATION,
    ENTITY_RUN,
    ENTITY_STEP,
    ENTITY_SUBJECT,
    STEP_KEY_SEP,
    EntityRef,
    Feedback,
    StepType,
    step_key,
)

from . import constants as C
from .relational.db import Database, now_iso


class FeedbackError(ValueError):
    """Base for the two refusals; the API maps each to its status."""


class UnknownTargetError(FeedbackError):
    """The session, turn or tool call is not in the store (404)."""


class InvalidFeedbackError(FeedbackError):
    """A malformed name, value, source or supersession (400)."""


_VOCABULARY = dict(C.FEEDBACK_VOCABULARY)

_ROW_COLS = (
    "f.id, f.session_ref, f.sequence_num, f.tool_sequence_num, f.name, "
    "f.value_bool, f.value_num, f.value_text, f.rationale, f.source_type, "
    "f.source_id, f.supersedes, f.created_at, later.id"
)
# The self-join that decides "current": `later` is the row that names
# this one, null when none does.
_ROW_FROM = (
    f"FROM {C.TBL_FEEDBACK} f "
    f"LEFT JOIN {C.TBL_FEEDBACK} later ON later.supersedes = f.id"
)


# ── typing ─────────────────────────────────────────────────────────────


def vocabulary() -> list[dict[str, Any]]:
    """The offered names with their types, for the API and the control.
    ``rating`` carries its bounds so the control can say them."""
    out: list[dict[str, Any]] = []
    for name, kind in C.FEEDBACK_VOCABULARY:
        entry: dict[str, Any] = {"name": name, "type": kind}
        if name == C.FEEDBACK_NAME_RATING:
            entry["min"], entry["max"] = C.FEEDBACK_RATING_MIN, C.FEEDBACK_RATING_MAX
        out.append(entry)
    return out


def coerce_value(name: str, value: Any) -> tuple[Optional[bool], Optional[float], Optional[str]]:
    """Return the ``(value_bool, value_num, value_text)`` triple for
    ``value`` under ``name``'s rules, or raise InvalidFeedbackError.
    Exactly one element is set."""
    required = _VOCABULARY.get(name)
    # bool first: isinstance(True, int) is True in Python.
    if isinstance(value, bool):
        kind = C.FEEDBACK_TYPE_BOOL
    elif isinstance(value, (int, float)):
        kind = C.FEEDBACK_TYPE_NUM
    elif isinstance(value, str):
        kind = C.FEEDBACK_TYPE_TEXT
    else:
        raise InvalidFeedbackError(
            f"feedback value must be a boolean, a number or text, not {type(value).__name__}"
        )
    if required is not None and kind != required:
        raise InvalidFeedbackError(f"feedback {name!r} takes a {required} value, not {kind}")
    if kind == C.FEEDBACK_TYPE_BOOL:
        return value, None, None
    if kind == C.FEEDBACK_TYPE_NUM:
        num = float(value)
        if num != num or num in (float("inf"), float("-inf")):
            raise InvalidFeedbackError("feedback number must be finite")
        if name == C.FEEDBACK_NAME_RATING and (
            num != int(num) or not C.FEEDBACK_RATING_MIN <= num <= C.FEEDBACK_RATING_MAX
        ):
            raise InvalidFeedbackError(
                f"feedback {name!r} is an integer from {C.FEEDBACK_RATING_MIN} to "
                f"{C.FEEDBACK_RATING_MAX}"
            )
        return None, num, None
    text = value.strip()
    if not text:
        raise InvalidFeedbackError("feedback text must not be blank")
    if len(text) > C.FEEDBACK_TEXT_MAX_CHARS:
        raise InvalidFeedbackError(f"feedback text is over {C.FEEDBACK_TEXT_MAX_CHARS} characters")
    return None, None, text


def _check_name(name: Any) -> str:
    if not isinstance(name, str) or not name.strip():
        raise InvalidFeedbackError("feedback name must be non-blank text")
    name = name.strip()
    if len(name) > C.FEEDBACK_NAME_MAX_CHARS:
        raise InvalidFeedbackError(f"feedback name is over {C.FEEDBACK_NAME_MAX_CHARS} characters")
    return name


def _check_rationale(rationale: Any) -> Optional[str]:
    if rationale is None:
        return None
    if not isinstance(rationale, str):
        raise InvalidFeedbackError("feedback rationale must be text")
    text = rationale.strip()
    if len(text) > C.FEEDBACK_RATIONALE_MAX_CHARS:
        raise InvalidFeedbackError(
            f"feedback rationale is over {C.FEEDBACK_RATIONALE_MAX_CHARS} characters"
        )
    return text or None


def _check_source(source_type: Any, source_id: Any) -> tuple[str, str]:
    if source_type not in C.FEEDBACK_SOURCE_TYPES:
        raise InvalidFeedbackError(
            f"unknown feedback source {source_type!r}; one of: {', '.join(C.FEEDBACK_SOURCE_TYPES)}"
        )
    if not isinstance(source_id, str) or not source_id.strip():
        raise InvalidFeedbackError("feedback source_id must be non-blank text")
    source_id = source_id.strip()
    if len(source_id) > C.FEEDBACK_SOURCE_ID_MAX_CHARS:
        raise InvalidFeedbackError(
            f"feedback source_id is over {C.FEEDBACK_SOURCE_ID_MAX_CHARS} characters"
        )
    return source_type, source_id


# ── targets ────────────────────────────────────────────────────────────


def _check_target(
    db: Database, session_id: int, sequence_num: Optional[int], tool_sequence_num: Optional[int]
) -> None:
    if db.query_one("SELECT 1 FROM copilot_session WHERE id = ?", (session_id,)) is None:
        raise UnknownTargetError(f"no session {session_id}")
    if sequence_num is None:
        if tool_sequence_num is not None:
            raise InvalidFeedbackError("a tool call target needs its turn's sequence_num")
        return
    turn = db.query_one(
        "SELECT id FROM copilot_turn WHERE session_id = ? AND sequence_num = ?",
        (session_id, sequence_num),
    )
    if turn is None:
        raise UnknownTargetError(f"no turn {sequence_num} in session {session_id}")
    if tool_sequence_num is None:
        return
    call = db.query_one(
        "SELECT 1 FROM copilot_tool_call WHERE turn_id = ? AND sequence_num = ?",
        (turn[0], tool_sequence_num),
    )
    if call is None:
        raise UnknownTargetError(
            f"no tool call {tool_sequence_num} in turn {sequence_num} of session {session_id}"
        )


def _check_supersedes(
    db: Database,
    session_id: int,
    supersedes: Any,
    sequence_num: Optional[int],
    tool_sequence_num: Optional[int],
    name: str,
) -> Optional[int]:
    if supersedes is None:
        return None
    if isinstance(supersedes, bool) or not isinstance(supersedes, int):
        raise InvalidFeedbackError("supersedes must be a feedback id")
    old = db.query_one(
        f"SELECT f.session_ref, f.sequence_num, f.tool_sequence_num, f.name, later.id, "
        f"f.target_type {_ROW_FROM} WHERE f.id = ?",
        (supersedes,),
    )
    if old is None or old[0] is None or int(old[0]) != session_id:
        raise InvalidFeedbackError(f"no feedback {supersedes} in session {session_id}")
    if old[4] is not None:
        raise InvalidFeedbackError(f"feedback {supersedes} is already superseded by {old[4]}")
    if old[5] is not None:
        raise InvalidFeedbackError(
            f"feedback {supersedes} is on a {old[5]} target, not a session, turn or tool call"
        )
    if (old[1], old[2]) != (sequence_num, tool_sequence_num):
        raise InvalidFeedbackError(f"feedback {supersedes} is on a different target")
    if old[3] != name:
        raise InvalidFeedbackError(f"feedback {supersedes} is named {old[3]!r}, not {name!r}")
    return supersedes


# ── write ──────────────────────────────────────────────────────────────


def add_feedback(
    db: Database,
    session_id: int,
    name: str,
    value: Any,
    source_type: str,
    source_id: str,
    *,
    rationale: Optional[str] = None,
    sequence_num: Optional[int] = None,
    tool_sequence_num: Optional[int] = None,
    supersedes: Optional[int] = None,
) -> dict[str, Any]:
    """Write one feedback row and return it as the API serves it.

    Raises UnknownTargetError for a session, turn or tool call that is
    not there and InvalidFeedbackError for everything the rules refuse.
    The caller supplies the source; the API's human route supplies the
    server's own developer id, never the client's.
    """
    name = _check_name(name)
    v_bool, v_num, v_text = coerce_value(name, value)
    rationale = _check_rationale(rationale)
    source_type, source_id = _check_source(source_type, source_id)
    _check_target(db, session_id, sequence_num, tool_sequence_num)
    supersedes = _check_supersedes(
        db, session_id, supersedes, sequence_num, tool_sequence_num, name
    )
    created_at = now_iso()
    new_id = _insert(
        db, created_at, supersedes, session_id, sequence_num, tool_sequence_num, name,
        (v_bool, v_num, v_text), rationale, source_type, source_id, (None, None, None),
    )
    return _row(
        (
            new_id, session_id, sequence_num, tool_sequence_num, name,
            v_bool, v_num, v_text, rationale, source_type, source_id,
            supersedes, created_at, None,
        )
    )


def _insert(
    db: Database, created_at: str, supersedes: Optional[int], session_ref: Optional[int],
    sequence_num: Optional[int], tool_sequence_num: Optional[int], name: str,
    values: tuple, rationale: Optional[str], source_type: str, source_id: str,
    target: tuple,
) -> int:
    """Insert one row and commit; the table's own refusals become
    InvalidFeedbackError."""
    try:
        new_id = db.insert_returning_id(
            f"""
            INSERT INTO {C.TBL_FEEDBACK}
                (session_ref, sequence_num, tool_sequence_num, name,
                 value_bool, value_num, value_text, rationale,
                 source_type, source_id, supersedes, created_at,
                 target_type, target_source_id, target_key)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            RETURNING id
            """,
            (
                session_ref, sequence_num, tool_sequence_num, name, *values, rationale,
                source_type, source_id, supersedes, created_at, *target,
            ),
        )
    except _integrity_error(db) as exc:
        # The table's own constraints are the last word: a writer that
        # superseded the same row between the check above and this insert
        # trips UNIQUE (supersedes); the CHECK catches a value shape the
        # store never produces. Either is a refusal, not a server fault.
        db.rollback()
        raise InvalidFeedbackError(
            f"feedback refused by the store: {exc}"
            if supersedes is None
            else f"feedback {supersedes} was superseded by another writer"
        ) from None
    db.commit()
    return int(new_id)


def _integrity_error(db: Database) -> type[Exception]:
    """The DB-API IntegrityError of whichever driver opened ``db``
    (sqlite3 or psycopg), so the store need not import either."""
    return importlib.import_module(type(db.conn).__module__.split(".")[0]).IntegrityError


# ── read ───────────────────────────────────────────────────────────────


def _row(r: tuple) -> dict[str, Any]:
    if r[5] is not None:
        value: Any = bool(r[5])
    elif r[6] is not None:
        value = float(r[6])
        # A whole number reads back as an int (a rating is 4, not 4.0),
        # within the range where the two agree exactly.
        if value.is_integer() and abs(value) < 2**53:
            value = int(value)
    else:
        value = r[7]
    return {
        "id": int(r[0]),
        "session_id": int(r[1]),
        "sequence_num": None if r[2] is None else int(r[2]),
        "tool_sequence_num": None if r[3] is None else int(r[3]),
        "name": r[4],
        "value": value,
        "rationale": r[8],
        "source_type": r[9],
        "source_id": r[10],
        "supersedes": None if r[11] is None else int(r[11]),
        "superseded_by": None if r[13] is None else int(r[13]),
        "created_at": r[12],
    }


def list_feedback(db: Database, session_id: int) -> list[dict[str, Any]]:
    """Every row on the session, current and superseded, newest first."""
    rows = db.query(
        f"SELECT {_ROW_COLS} {_ROW_FROM} WHERE f.session_ref = ? AND f.target_type IS NULL "
        "ORDER BY f.created_at DESC, f.id DESC",
        (session_id,),
    )
    return [_row(r) for r in rows]


def current_feedback(db: Database, session_id: int) -> list[dict[str, Any]]:
    """The session's current rows (no later row names them), oldest
    first so a target's list reads in the order it was given. One query
    for the whole session; the detail payload folds it by target."""
    rows = db.query(
        f"SELECT {_ROW_COLS} {_ROW_FROM} WHERE f.session_ref = ? AND f.target_type IS NULL "
        "AND later.id IS NULL "
        "ORDER BY f.created_at ASC, f.id ASC",
        (session_id,),
    )
    return [_row(r) for r in rows]


def fold_by_target(
    rows: list[dict[str, Any]],
) -> tuple[list[dict[str, Any]], dict[int, list[dict[str, Any]]], dict[tuple[int, int], list[dict[str, Any]]]]:
    """Split current rows into (session-level, by turn sequence, by
    (turn sequence, tool sequence)) for the detail payload."""
    on_session: list[dict[str, Any]] = []
    on_turn: dict[int, list[dict[str, Any]]] = {}
    on_call: dict[tuple[int, int], list[dict[str, Any]]] = {}
    for row in rows:
        seq, tseq = row["sequence_num"], row["tool_sequence_num"]
        if seq is None:
            on_session.append(row)
        elif tseq is None:
            on_turn.setdefault(seq, []).append(row)
        else:
            on_call.setdefault((seq, tseq), []).append(row)
    return on_session, on_turn, on_call


# ── feedback on any record (#583, FR-20) ───────────────────────────────

#: Target types stored with target columns; an agent_record target is an
#: ordinary session row.
_ENTITY_TARGETS = (ENTITY_RUN, ENTITY_STEP, ENTITY_OBSERVATION, ENTITY_ARTIFACT, ENTITY_SUBJECT)
_TARGET_SOURCE_MAX, _TARGET_KEY_MAX = 120, 400
_TEXT_STEP_TYPES = (StepType.PROMPT.value, StepType.HUMAN_INPUT.value, StepType.MESSAGE.value)

_ENTITY_COLS = _ROW_COLS + ", f.target_type, f.target_source_id, f.target_key"


def _session_of(db: Database, copilot: str, native_id: str) -> Optional[int]:
    row = db.query_one(
        "SELECT id FROM copilot_session WHERE copilot = ? AND session_id = ?",
        (copilot, native_id),
    )
    return None if row is None else int(row[0])


def _integer_text(text: str) -> bool:
    """Whether ``text`` is a plain base-10 integer an int64 column holds."""
    return text.isascii() and text.isdigit() and int(text) <= C.INT64_MAX


def _split_step_key(key: str) -> tuple[str, int]:
    native_id, sep, seq = key.rpartition(STEP_KEY_SEP)
    if not sep or not native_id or not _integer_text(seq):
        raise InvalidFeedbackError(f"a step key is '<native_id>{STEP_KEY_SEP}<seq>', got {key!r}")
    return native_id, int(seq)


def _check_observation_key(key: str) -> None:
    """An observation key made of digits is a row id: it must be one a
    column holds (ASCII digits, within int64). Other text is a well-formed
    key that no observation has."""
    if key.isdigit() and not _integer_text(key):
        raise InvalidFeedbackError(f"an observation key is a row id, got {key!r}")


def _check_target_text(target: EntityRef) -> None:
    """Refuse a target whose source id or key is not non-blank text of a
    storable length."""
    for what, text, limit in (("source_id", target.source_id, _TARGET_SOURCE_MAX),
                              ("key", target.key, _TARGET_KEY_MAX)):
        if not isinstance(text, str) or not text.strip():
            raise InvalidFeedbackError(f"feedback target {what} must be non-blank text")
        if len(text) > limit:
            raise InvalidFeedbackError(f"feedback target {what} is over {limit} characters")


def _check_entity_target(db: Database, target: EntityRef) -> Optional[int]:
    """Refuse a target that is malformed or, where it can be checked,
    absent; return the ``session_ref`` the row takes (a step's session,
    else None). ``artifact`` and ``subject`` are accepted as named. An
    ``observation`` is addressed by its row id, and its ``source_id`` is
    the source of what it observes (the observation's ``target_source_id``,
    which for an observation a run carries is that run's source)."""
    _check_target_text(target)
    if target.type == ENTITY_STEP:
        native_id, seq = _split_step_key(target.key)
        session = _session_of(db, target.source_id, native_id)
        if session is not None and db.query_one(
            f"SELECT 1 FROM {C.TBL_AGENT_STEP} WHERE session_ref = ? AND seq = ?", (session, seq)
        ) is not None:
            return session
        raise UnknownTargetError(f"no step {target.key!r} of {target.source_id!r}")
    if target.type == ENTITY_RUN:
        if db.query_one(
            f"SELECT 1 FROM {C.TBL_RUN} WHERE source_id = ? AND run_key = ?",
            (target.source_id, target.key),
        ) is None:
            raise UnknownTargetError(f"no run {target.key!r} of {target.source_id!r}")
    elif target.type == ENTITY_OBSERVATION:
        found = None
        _check_observation_key(target.key)
        if target.key.isdigit():
            found = db.query_one(
                f"SELECT target_source_id FROM {C.TBL_OBSERVATION} WHERE id = ?", (int(target.key),))
        if found is None:
            raise UnknownTargetError(f"no observation {target.key!r}")
        if found[0] != target.source_id:
            raise InvalidFeedbackError(
                f"observation {target.key} belongs to {found[0]!r}, not {target.source_id!r}"
            )
    elif target.type not in (ENTITY_ARTIFACT, ENTITY_SUBJECT):
        raise InvalidFeedbackError(
            f"unknown feedback target type {target.type!r}; one of: "
            f"{', '.join((ENTITY_AGENT_RECORD,) + _ENTITY_TARGETS)}"
        )
    return None


def _supersedes_id(value: Optional[str]) -> Optional[int]:
    if value is None:
        return None
    if not isinstance(value, str) or not value.isdigit():
        raise InvalidFeedbackError("supersedes must be a feedback id")
    return int(value)


def _entity_row(r: tuple) -> dict[str, Any]:
    out = _row((r[0], r[1] or 0) + tuple(r[2:14]))
    out["session_id"] = None if r[1] is None else int(r[1])
    out.update(target_type=r[14], target_source_id=r[15], target_key=r[16])
    return out


def add_feedback_record(db: Database, feedback: Feedback) -> dict[str, Any]:
    """Write a ``Feedback`` on any ``EntityRef`` under the rules of
    ``add_feedback`` and return the row. An ``agent_record`` target is a
    session-level row (the Studio shows it) and the dict is exactly
    ``add_feedback``'s; any other target is stored with its target
    columns and the dict also carries ``target_type``,
    ``target_source_id`` and ``target_key``. Supersession needs the same
    target and name. ``UnknownTargetError`` for a target that is not
    there, ``InvalidFeedbackError`` for everything the rules refuse
    (including a ``None`` ``source_id``)."""
    target = feedback.target
    supersedes = _supersedes_id(feedback.supersedes)
    if target.type == ENTITY_AGENT_RECORD:
        session = _session_of(db, target.source_id, target.key)
        if session is None:
            raise UnknownTargetError(f"no agent record {target.key!r} of {target.source_id!r}")
        return add_feedback(
            db, session, feedback.name, feedback.value, feedback.source, feedback.source_id,
            rationale=feedback.rationale, supersedes=supersedes,
        )
    name = _check_name(feedback.name)
    values = coerce_value(name, feedback.value)
    rationale = _check_rationale(feedback.rationale)
    source_type, source_id = _check_source(feedback.source, feedback.source_id)
    session_ref = _check_entity_target(db, target)
    if supersedes is not None:
        old = db.query_one(
            f"SELECT f.target_type, f.target_source_id, f.target_key, f.name, later.id "
            f"{_ROW_FROM} WHERE f.id = ?",
            (supersedes,),
        )
        if old is None:
            raise InvalidFeedbackError(f"no feedback {supersedes}")
        if old[0] is None:
            raise InvalidFeedbackError(
                f"feedback {supersedes} is a session, turn or tool-call row, "
                f"not on the {target.type} target"
            )
        if old[:3] != (target.type, target.source_id, target.key):
            raise InvalidFeedbackError(f"feedback {supersedes} is on a different target")
        if old[4] is not None:
            raise InvalidFeedbackError(f"feedback {supersedes} is already superseded by {old[4]}")
        if old[3] != name:
            raise InvalidFeedbackError(f"feedback {supersedes} is named {old[3]!r}, not {name!r}")
    created_at = now_iso()
    new_id = _insert(
        db, created_at, supersedes, session_ref, None, None, name, values, rationale,
        source_type, source_id, (target.type, target.source_id, target.key),
    )
    row = db.query_one(f"SELECT {_ENTITY_COLS} {_ROW_FROM} WHERE f.id = ?", (new_id,))
    return _entity_row(row)


def _step_position(db: Database, session: int, seq: int) -> Optional[tuple[int, Optional[int]]]:
    """``(turn sequence_num, tool sequence_num or None)`` a step has in
    the legacy tables: a tool call is its position among the turn's tool
    calls, the turn's first text step is the turn."""
    step = db.query_one(
        f"SELECT step_type, turn_seq FROM {C.TBL_AGENT_STEP} WHERE session_ref = ? AND seq = ?",
        (session, seq),
    )
    if step is None or step[1] is None:
        return None
    if step[0] == StepType.TOOL_CALL.value:
        calls = [int(r[0]) for r in db.query(
            f"SELECT seq FROM {C.TBL_AGENT_STEP} WHERE session_ref = ? AND turn_seq = ? "
            "AND step_type = ? ORDER BY seq", (session, step[1], step[0]))]
        return int(step[1]), calls.index(seq)
    if turn_step(db, session, int(step[1])) == seq:
        return int(step[1]), None
    return None


def turn_step(db: Database, session: int, turn_seq: int) -> Optional[int]:
    """The step that stands for turn ``turn_seq``: its first prompt,
    human_input or message step. ``None`` when the turn has none (a
    tool_call can open an assistant turn): no other step stands for it,
    or the turn and its first tool call would be one target."""
    steps = [(int(r[0]), r[1]) for r in db.query(
        f"SELECT seq, step_type FROM {C.TBL_AGENT_STEP} WHERE session_ref = ? AND turn_seq = ? "
        "ORDER BY seq", (session, turn_seq))]
    for seq, step_type in steps:
        if step_type in _TEXT_STEP_TYPES:
            return seq
    return None


def _position_step(db: Database, session: int, seq: int, tool_seq: Optional[int]) -> Optional[int]:
    if tool_seq is None:
        return turn_step(db, session, seq)
    calls = [int(r[0]) for r in db.query(
        f"SELECT seq FROM {C.TBL_AGENT_STEP} WHERE session_ref = ? AND turn_seq = ? "
        "AND step_type = ? ORDER BY seq", (session, seq, StepType.TOOL_CALL.value))]
    return calls[tool_seq] if 0 <= tool_seq < len(calls) else None


def _contract(row: dict[str, Any], target: EntityRef) -> Feedback:
    return Feedback(
        target=target, name=row["name"], value=row["value"], source=row["source_type"],
        source_id=row["source_id"], rationale=row["rationale"],
        supersedes=None if row["supersedes"] is None else str(row["supersedes"]),
    )


def to_contract(row: dict[str, Any], db: Optional[Database] = None) -> Feedback:
    """A feedback row as a ``Feedback``. A row with target columns (from
    ``add_feedback_record``) needs no store; a legacy session, turn or
    tool-call row does (``db``): it targets the session's ``agent_record``,
    or the ``step`` whose turn and tool position match. ``ValueError``
    without ``db`` for a legacy row, ``UnknownTargetError`` when no step
    matches."""
    if row.get("target_type") is not None:
        return _contract(row, EntityRef(row["target_type"], row["target_source_id"], row["target_key"]))
    if db is None:
        raise ValueError("a session, turn or tool-call feedback row needs the store to be addressed")
    session = db.query_one(
        "SELECT copilot, session_id FROM copilot_session WHERE id = ?", (row["session_id"],)
    )
    if session is None:
        raise UnknownTargetError(f"no session {row['session_id']}")
    if row["sequence_num"] is None:
        return _contract(row, EntityRef(ENTITY_AGENT_RECORD, session[0], session[1]))
    seq = _position_step(db, row["session_id"], row["sequence_num"], row["tool_sequence_num"])
    if seq is None:
        raise UnknownTargetError(
            f"no step matches turn {row['sequence_num']} of session {row['session_id']}"
        )
    return _contract(row, EntityRef(ENTITY_STEP, session[0], step_key(session[1], seq)))


def list_feedback_for(db: Database, target: EntityRef) -> list[Feedback]:
    """Every row on ``target``, current and superseded, oldest first. An
    ``agent_record`` has its session-level rows, a ``step`` also the
    legacy turn or tool-call rows that address it; the other types have
    the rows written with ``add_feedback_record``."""
    _check_target_text(target)
    if target.type == ENTITY_OBSERVATION:
        _check_observation_key(target.key)
    out: list[tuple[int, Feedback]] = []
    for r in db.query(
        f"SELECT {_ENTITY_COLS} {_ROW_FROM} WHERE f.target_type = ? AND f.target_source_id = ? "
        "AND f.target_key = ? ORDER BY f.id",
        (target.type, target.source_id, target.key),
    ):
        out.append((int(r[0]), _contract(_entity_row(r), target)))
    legacy_where: Optional[tuple[int, Optional[int], Optional[int]]] = None
    if target.type == ENTITY_AGENT_RECORD:
        session = _session_of(db, target.source_id, target.key)
        if session is not None:
            legacy_where = (session, None, None)
    elif target.type == ENTITY_STEP:
        native_id, seq = _split_step_key(target.key)
        session = _session_of(db, target.source_id, native_id)
        position = None if session is None else _step_position(db, session, seq)
        if position is not None:
            legacy_where = (session, position[0], position[1])
    if legacy_where is not None:
        session, turn, tool = legacy_where
        where, params = "f.session_ref = ? AND f.target_type IS NULL", [session]
        for column, value in (("sequence_num", turn), ("tool_sequence_num", tool)):
            if value is None:
                where += f" AND f.{column} IS NULL"
            else:
                where += f" AND f.{column} = ?"
                params.append(value)
        for r in db.query(
            f"SELECT {_ROW_COLS} {_ROW_FROM} WHERE {where} ORDER BY f.id", params
        ):
            out.append((int(r[0]), _contract(_row(r), target)))
    return [fb for _, fb in sorted(out, key=lambda item: item[0])]
