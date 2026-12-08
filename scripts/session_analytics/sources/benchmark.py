# session_analytics.sources.benchmark — benchmark attempts as runs (#583).
#
# BenchmarkRunSource reads the ``run-record.json`` files under a benchmark
# runs root (and the sibling ``score.json``) into Run records (plan Phase 7,
# FR-19). The parsing is correlate's own — one reader of those files — and
# ``session-analytics correlate`` stores the runs beside the unchanged
# ``benchmark_result`` rows. No agent record is yielded: the session a
# record names is a slot of its run.

from __future__ import annotations

import os
from pathlib import Path
from typing import Any, Optional

from agentic_records.compat import _epoch
from agentic_records.model import (
    CONTRACT_VERSION,
    ENTITY_AGENT_RECORD,
    ENTITY_RUN,
    AgentSlot,
    Authority,
    Capabilities,
    EntityRef,
    Observation,
    Run,
    Subject,
)
from agentic_records.protocols import RecordRef

from .. import constants as C
from .. import correlate as cor

#: The slot the one session of an attempt takes in its run.
SESSION_SLOT_SEQ = 0


def _all_unknown() -> Capabilities:
    return Capabilities(
        human_turns=None, prompt=None, tool_input=None, tool_output=None,
        tool_exit_status=None, tool_duration=None, thinking=None, tokens=None,
        cost=None, timestamps=None, turn_identity=None, delegation=None,
    )


def _score_facts(score: cor.Score) -> tuple[tuple[str, Any], ...]:
    """The score facts that are present, as ``(observation name, value)``
    in a fixed order. A missing fact is no observation: absent is not zero."""
    return tuple(
        (name, value) for name, value in (
            (C.OBS_CHECK_TESTS, score.tests_passed),
            (C.OBS_CHECK_LINT, score.lint_passed),
            (C.OBS_CHECK_TYPECHECK, score.typecheck_passed),
            (C.OBS_BENCHMARK_ELAPSED, score.elapsed_seconds),
            (C.OBS_CHANGE_FILES_CHANGED, score.files_changed),
            (C.OBS_CHANGE_LINES_ADDED, score.lines_added),
            (C.OBS_CHANGE_LINES_REMOVED, score.lines_removed),
        ) if value is not None
    )


def run_from_record(record: cor.RunRecord) -> Run:
    """The ``Run`` of one attempt: its key is the attempt directory
    (``record.run_dir``, as ``correlate`` resolves it), its ``outcome`` is
    the score's ``result`` verbatim, and each score fact present is an
    ``Observation`` from the pipeline on the run. The session the record
    names is the run's one agent slot, in the claude-code backend that
    ``correlate`` links; a record of another backend names no slot, as it
    links no session. A record with no parsed score is a run with no
    outcome, subject or observation."""
    score = record.score
    source_id = C.SOURCE_BENCHMARK
    target = EntityRef(ENTITY_RUN, source_id, record.run_dir)
    agents: tuple[AgentSlot, ...] = ()
    if record.session_id and cor.in_scope(record, C.COPILOT_CLAUDE_CODE):
        agents = (AgentSlot(
            record=EntityRef(ENTITY_AGENT_RECORD, C.COPILOT_CLAUDE_CODE, record.session_id),
            role=record.backend_id or (score.backend_id if score else None),
            seq=SESSION_SLOT_SEQ,
        ),)
    if score is None:
        return Run(source_id=source_id, run_key=record.run_dir,
                   workflow=C.RUN_WORKFLOW_BENCHMARK, agents=agents,
                   job_type=C.RUN_JOB_TYPE_BENCHMARK)
    return Run(
        source_id=source_id,
        run_key=record.run_dir,
        workflow=score.benchmark_id or C.RUN_WORKFLOW_BENCHMARK,
        agents=agents,
        job_type=C.RUN_JOB_TYPE_BENCHMARK,
        subjects=(
            () if score.task_id is None
            else (Subject(C.SUBJECT_BENCHMARK_TASK, score.task_id),)
        ),
        outcome=score.result,
        observations=tuple(
            Observation(target=target, name=name, value=value, authority=Authority.PIPELINE)
            for name, value in _score_facts(score)
        ),
        attributes={C.BM_ATTR_RUN_ID: score.run_id, C.BM_ATTR_ATTEMPT: score.attempt},
    )


def _mtime(path: Path) -> Optional[float]:
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def _record_paths(root: Path) -> list[Path]:
    """Every ``run-record.json`` under ``root``, path-sorted. A directory
    that cannot be read is skipped, never fatal."""
    found: list[Path] = []
    for dirpath, _dirs, files in os.walk(Path(root).resolve()):
        if C.RUN_RECORD_FILENAME in files:
            found.append(Path(dirpath) / C.RUN_RECORD_FILENAME)
    return sorted(found)


class BenchmarkRunSource:
    """The attempts under a benchmark runs root as ``Run`` records."""

    source_id = C.SOURCE_BENCHMARK
    contract_version = CONTRACT_VERSION
    capabilities = _all_unknown()

    def discover(self, root: Optional[Path], *, since: Optional[str] = None) -> list[RecordRef]:
        """One ref per ``run-record.json``; ``root`` ``None`` is the
        configured benchmark runs root (nothing when none is set). A
        missing root yields nothing. ``since`` is inclusive on the newer
        of the record and its score."""
        if root is None:
            from ..config import load_config
            configured = load_config().benchmark_runs_root
            if not configured:
                return []
            root = Path(configured)
        if not Path(root).is_dir():
            return []
        cutoff = None if since is None else _epoch(since)
        refs: list[RecordRef] = []
        for path in _record_paths(Path(root)):
            mtimes = [m for m in (_mtime(path), _mtime(path.parent / C.SCORE_FILENAME))
                      if m is not None]
            mtime = max(mtimes, default=0.0)
            if cutoff is not None and mtime < cutoff:
                continue
            refs.append(RecordRef(
                source_id=self.source_id,
                native_id=str(path.parent),
                source_files=(path,),
                latest_mtime=mtime,
            ))
        return refs

    def load(self, ref: RecordRef) -> list[Run]:
        """The run of one attempt. ``OSError`` / ``ValueError`` when its
        run-record cannot be read."""
        return [run_from_record(cor.read_run_record(Path(ref.source_files[0])))]
