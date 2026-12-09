# session_analytics.ingest.run_guard — what a Run a source yields through
# ``ingest()`` must pass before it is stored (#583, M4 of the PR review).
#
# A native record is checked, redacted and held to its project's opt-out
# before it is written; a Run a source yields gets the same three
# guarantees here: it is stored only for the source that owns its id, its
# text goes through the redaction the ref's sessions were stored under, and
# it names only records that are in the store.

from __future__ import annotations

import dataclasses
from typing import Any, Mapping

from agentic_records.model import (
    ENTITY_AGENT_RECORD,
    ENTITY_STEP,
    STEP_KEY_SEP,
    EntityRef,
    Run,
)

from .. import constants as C
from ..relational.db import Database
from . import redaction, scrub


def owns(source_id: str, run: Run) -> bool:
    """Whether ``source_id`` may store ``run``: the run carries its id, and
    that id is not one a dedicated command stores."""
    return run.source_id == source_id and source_id not in C.DEDICATED_RUN_COMMANDS


def storable(run: Run) -> bool:
    """Whether the run's integers fit the store: every agent slot's ``seq``
    is within 64 bits (the run has no row to be otherwise)."""
    return all(scrub.in_int64(slot.seq) for slot in run.agents)


def _text(value: Any, mode: str) -> Any:
    return redaction.redact_text(value, mode) if isinstance(value, str) else value


def _attributes(attributes: Mapping[str, Any], mode: str) -> dict[str, Any]:
    return {key: _text(value, mode) for key, value in attributes.items()}


def redact_run(run: Run, mode: str) -> Run:
    """``run`` with its string content redacted under ``mode``: attributes,
    observation values and attributes, and expectation statements. Paths
    (artifacts, evidence) are kept, as the stored record's artifacts are."""
    return dataclasses.replace(
        run,
        attributes=_attributes(run.attributes, mode),
        expectations=tuple(
            dataclasses.replace(e, statement=_text(e.statement, mode)) for e in run.expectations
        ),
        observations=tuple(
            dataclasses.replace(o, value=_text(o.value, mode), attributes=_attributes(o.attributes, mode))
            for o in run.observations
        ),
    )


def _stored(db: Database, source_id: str, native_id: str) -> bool:
    return db.query_one(
        "SELECT 1 FROM copilot_session WHERE copilot = ? AND session_id = ?", (source_id, native_id)
    ) is not None


def _names_stored_record(db: Database, ref: EntityRef) -> bool:
    """Whether ``ref``, an agent record or a step of one, is in the store."""
    if ref.type == ENTITY_AGENT_RECORD:
        return _stored(db, ref.source_id, ref.key)
    native_id = ref.key.rpartition(STEP_KEY_SEP)[0]
    return bool(native_id) and _stored(db, ref.source_id, native_id)


def only_stored_records(db: Database, run: Run) -> Run:
    """``run`` without the agent slots that name a record the store does not
    hold and the observations whose target is such a record or one of its
    steps (a session of an opted-out project ingested from another ref must
    not be named by a run of this one)."""
    def names_missing(ref: EntityRef) -> bool:
        return ref.type in (ENTITY_AGENT_RECORD, ENTITY_STEP) and not _names_stored_record(db, ref)

    return dataclasses.replace(
        run,
        agents=tuple(
            slot for slot in run.agents
            if slot.record.type == ENTITY_AGENT_RECORD and _names_stored_record(db, slot.record)
        ),
        observations=tuple(o for o in run.observations if not names_missing(o.target)),
    )
