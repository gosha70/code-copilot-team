# session_analytics.eventlog — `session-analytics eventlog` (#583, FR-26).
#
# Projects the stored agent records and runs through the default projector
# and writes the events as an OCEL 2.0 JSON document. Records are read as
# STORED (after redaction, rule 7); no source file is read.
#
# What an event carries is decided by the projector: ids, the canonical tool
# name, is_error, exit_status, native status, observation name, authority
# and state, and the actor, lifecycle and time basis. Never text, tool input
# or output. What the objects carry is a key: a record's source and native
# id, a run's source and run key, a subject's type and key.
#
# Floors (#487), as `evaluate` applies them: a session of a project now
# configured `ingest: off` contributes no event and no object, and neither
# does a run whose key names such a project's path, nor an observation about
# such a session; a session recorded under a looser mode than its project's
# current one is projected as its text may leave.
#
# One record or run that cannot be read never stops the pass: it is counted,
# and logged by row id with the exception's class only.

from __future__ import annotations

import logging
from pathlib import Path
from typing import Any, Optional, Union

from agentic_records.builtin.ocel import Ocel2JsonSink
from agentic_records.builtin.projector import (
    DefaultProjector,
    default_process_definitions,
    select_process,
)
from agentic_records.model import (
    CONTRACT_VERSION,
    ENTITY_AGENT_RECORD,
    ENTITY_STEP,
    STEP_KEY_SEP,
    AgentRecord,
    LogEvent,
    Run,
)

from . import constants as C
from .evaluate import as_it_leaves
from .ingest.redaction import OutboundPolicy
from .relational.db import Database, apply_ddl
from .relational.records import iter_session_refs, load_agent_record
from .relational.runs import load_run

_log = logging.getLogger(__name__)

PROVENANCE_CONTRACT_VERSION = "contract_version"
PROVENANCE_PROJECTOR = "projector"
PROVENANCE_PROCESS = "process"


def known_processes() -> list[str]:
    """The process keys ``--process`` accepts."""
    return sorted(default_process_definitions())


def _names_left_out_session(event: LogEvent, policy: OutboundPolicy) -> bool:
    """Whether an object of ``event`` is a record or a step of a session
    that may not leave the machine."""
    for obj in event.objects:
        if obj.type == ENTITY_AGENT_RECORD and not policy.keeps_key(obj.key):
            return True
        if obj.type == ENTITY_STEP and not policy.keeps_key(obj.key.rsplit(STEP_KEY_SEP, 1)[0]):
            return True
    return False


def _load_items(db: Database, policy: OutboundPolicy, stats: dict[str, int]) -> list[Union[AgentRecord, Run]]:
    items: list[Union[AgentRecord, Run]] = []
    for session_ref in iter_session_refs(db):
        if not policy.keeps(session_ref):
            continue
        try:
            items.append(as_it_leaves(load_agent_record(db, session_ref), session_ref, policy))
        except Exception as exc:  # noqa: BLE001 — one unreadable record must not stop the pass
            stats[C.EVENTLOG_UNREADABLE_RECORDS] += 1
            _log.warning("eventlog: the record of session row %s is unreadable (%s)", session_ref, type(exc).__name__)
    rows = db.query(f"SELECT id, run_key FROM {C.TBL_RUN} ORDER BY source_id, run_key, id")
    for run_id, run_key in rows:
        if policy.names_project(run_key):
            stats[C.EVENTLOG_LEFT_OUT_RUNS] += 1
            continue
        try:
            items.append(load_run(db, int(run_id)))
        except Exception as exc:  # noqa: BLE001
            stats[C.EVENTLOG_UNREADABLE_RUNS] += 1
            _log.warning("eventlog: the run row %s is unreadable (%s)", run_id, type(exc).__name__)
    return items


def export_eventlog(
    dsn: str,
    out: Path,
    *,
    process: Optional[str] = None,
    cfg: Any = None,
    stats: Optional[dict[str, int]] = None,
) -> dict:
    """Write the OCEL 2.0 JSON event log of the stored records and runs to
    ``out`` and return the sink's summary (``events_written``,
    ``events_without_time``, ``objects_written``, ``path``).

    ``process`` names a process of ``vocab/activities.json``; the events are
    then those ``select_process`` keeps. ``LookupError`` for an unknown
    key. ``stats``, when given, receives the counts of records and runs that
    could not be read or were left out (``C.EVENTLOG_*``).
    """
    definitions = default_process_definitions()
    if process is not None and process not in definitions:
        raise LookupError(f"unknown process {process!r}; known: {', '.join(sorted(definitions))}")
    counts = {C.EVENTLOG_UNREADABLE_RECORDS: 0, C.EVENTLOG_UNREADABLE_RUNS: 0, C.EVENTLOG_LEFT_OUT_RUNS: 0}
    db = Database.connect(dsn)
    try:
        apply_ddl(db)
        policy = OutboundPolicy.load(db, cfg)
        items = _load_items(db, policy, counts)
    finally:
        db.close()
    projector = DefaultProjector()
    events = [e for e in projector.project(items) if not _names_left_out_session(e, policy)]
    if process is not None:
        events = select_process(events, definitions[process])
    provenance: dict[str, Any] = {
        PROVENANCE_CONTRACT_VERSION: CONTRACT_VERSION,
        PROVENANCE_PROJECTOR: projector.projector_id,
    }
    if process is not None:
        provenance[PROVENANCE_PROCESS] = process
    summary = dict(Ocel2JsonSink(out).write(events, provenance=provenance))
    if stats is not None:
        stats.update(counts)
    return summary
