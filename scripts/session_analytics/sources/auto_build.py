# session_analytics.sources.auto_build — the auto-build ledger as runs (#583).
#
# AutoBuildLedgerSource reads the ledgers the auto-build driver writes under
# the ledger root into Run records (plan D19, FR-18): the reading itself is
# expectations.read_ledger, so there is one ledger parser. The run key is
# built in one place, auto_build_run_key.

from __future__ import annotations

from pathlib import Path
from typing import Any, Optional

from agentic_records.compat import _epoch
from agentic_records.model import (
    CONTRACT_VERSION,
    ENTITY_AGENT_RECORD,
    ENTITY_RUN,
    AgentSlot,
    ArtifactRef,
    Authority,
    Capabilities,
    EntityRef,
    Expectation,
    ExpectationState,
    Observation,
    Run,
    Subject,
)
from agentic_records.protocols import RecordRef

from .. import constants as C
from .. import expectations as exp

RUN_KEY_SEP = ":"

_LEDGER_FILES = (
    C.LEDGER_STATE_FILE, C.LEDGER_EVENTS_FILE, C.LEDGER_FROZEN_CONTRACT_FILE,
    C.LEDGER_VERIFICATION_FILE,
)


def ledger_run_key(feature_id: Optional[str], attempt_id: str, ledger_name: str) -> str:
    """The run key of one ledger — the only place it is formed from a
    ledger's own facts: a ledger that names no feature is the feature of
    its directory, as ``expectations.read_ledger`` has always read it."""
    return auto_build_run_key(feature_id or ledger_name, attempt_id)


class LedgerSkipped(ValueError):
    """A ledger directory that yields no run, and why (today's skip
    reason). ``path`` is the ledger directory."""

    def __init__(self, path: str, reason: str) -> None:
        super().__init__(f"{path}: {reason}")
        self.path = path
        self.reason = reason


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


def _mtime(path: Path) -> Optional[float]:
    """The modification time of a regular file or directory, or None when
    it cannot be read — absent, or inside a directory this process may not
    enter. Such a ledger is still listed; ``load`` reports why it is not a
    run."""
    try:
        return path.stat().st_mtime
    except OSError:
        return None


def _all_unknown() -> Capabilities:
    return Capabilities(
        human_turns=None, prompt=None, tool_input=None, tool_output=None,
        tool_exit_status=None, tool_duration=None, thinking=None, tokens=None,
        cost=None, timestamps=None, turn_identity=None, delegation=None,
    )


class AutoBuildLedgerSource:
    """The auto-build ledgers under ``<root>/auto-build`` and
    ``<root>/auto-build-archive`` as ``Run`` records. It yields no agent
    records: the sessions a ledger names are slots of its run."""

    source_id = C.SOURCE_AUTO_BUILD
    contract_version = CONTRACT_VERSION
    capabilities = _all_unknown()

    def discover(self, root: Optional[Path], *, since: Optional[str] = None) -> list[RecordRef]:
        """One ref per ledger directory; ``root`` ``None`` is the
        configured ``auto_build.ledger_root``. A root that is missing
        yields nothing. ``since`` is inclusive on the newest ledger file."""
        if root is None:
            from ..config import load_config
            root = Path(load_config().auto_build.ledger_root)
        cutoff = None if since is None else _epoch(since)
        refs: list[RecordRef] = []
        for sub in C.AUTO_BUILD_SUBDIRS:
            base = Path(root) / sub
            if not base.is_dir():
                continue
            for ledger in sorted(p for p in base.iterdir() if p.is_dir()):
                mtimes = {n: _mtime(ledger / n) for n in _LEDGER_FILES}
                files = tuple(ledger / n for n in _LEDGER_FILES if mtimes[n] is not None)
                mtime = max((m for m in mtimes.values() if m is not None),
                            default=_mtime(ledger) or 0.0)
                if cutoff is not None and mtime < cutoff:
                    continue
                refs.append(RecordRef(
                    source_id=self.source_id,
                    native_id=str(ledger),
                    source_files=files,
                    latest_mtime=mtime,
                    metadata={C.REF_META_LEDGER_ROOT: sub},
                ))
        return refs

    def load(self, ref: RecordRef) -> list[Run]:
        """The run of one ledger. ``LedgerSkipped`` when the ledger holds
        none: unreadable state, no attempt id, no frozen contract, no
        ``init`` event, or an attempt id that cannot be part of a key."""
        return [self.read(ref)[0]]

    def read(self, ref: RecordRef) -> "tuple[Run, exp.LedgerRun]":
        """``load``, with the ledger as read — for a caller that needs more
        of it than the run keeps (the frozen contract's own entries)."""
        ledger = Path(ref.native_id)
        ledger_root = str(ref.metadata[C.REF_META_LEDGER_ROOT])
        ledger_run, skip = exp.read_ledger(ledger, ledger_root)
        if ledger_run is None:
            raise LedgerSkipped(skip.path, skip.reason)
        fingerprint = exp.run_fingerprint(ledger_run)
        if fingerprint is None:
            raise LedgerSkipped(str(ledger), f"no readable {C.LEDGER_EVENT_INIT} event")
        try:
            run_key = ledger_run_key(ledger_run.feature_id, ledger_run.attempt_id, ledger.name)
        except ValueError as err:
            raise LedgerSkipped(str(ledger), str(err)) from None
        target = EntityRef(ENTITY_RUN, self.source_id, run_key)

        expectations: list[Expectation] = []
        observations: list[Observation] = []
        for verifier in exp.verifier_set(ledger_run.contract):
            fr, frozen_sha = verifier.get("fr"), verifier.get("statement_sha")
            if not isinstance(fr, str) or not isinstance(frozen_sha, str):
                continue
            if any(e.id == fr for e in expectations):
                continue
            expectations.append(Expectation(
                id=fr, source=C.EXPECTATION_SOURCE_SPEC, statement_digest=frozen_sha,
                statement=None, authority=Authority.HUMAN,
            ))
            for ordinal, row in enumerate(exp.results_for(ledger_run, fr)):
                observations.append(Observation(
                    target=target,
                    name=f"{C.OBS_VERIFIER_PREFIX}{row.kind}",
                    value=row.green,
                    authority=Authority.PIPELINE,
                    expectation_id=fr,
                    state=_state_of(row),
                    evidence=(None if row.log_path is None
                              else ArtifactRef(kind=C.ARTIFACT_KIND_LOG, path=row.log_path)),
                    attributes={
                        C.AB_OBS_ATTR_ORDINAL: ordinal,
                        C.AB_OBS_ATTR_VERIFIER: row.verifier,
                        C.AB_OBS_ATTR_WAIVED: row.waived,
                        C.AB_OBS_ATTR_DETAIL: row.detail,
                        C.AB_OBS_ATTR_EVIDENCE: row.evidence,
                    },
                ))
        agents = tuple(
            AgentSlot(
                record=EntityRef(ENTITY_AGENT_RECORD, C.COPILOT_CLAUDE_CODE, session_id),
                role=None if phase is None else f"{C.LEDGER_PHASE_DIR_PREFIX}{phase}",
                seq=seq,
            )
            for seq, (session_id, phase) in enumerate(ledger_run.sessions)
        )
        attributes: dict[str, Any] = {
            C.AB_ATTR_FEATURE_ID: ledger_run.feature_id,
            C.AB_ATTR_ATTEMPT_ID: ledger_run.attempt_id,
            C.AB_ATTR_STATUS: ledger_run.status,
            C.AB_ATTR_RUN_FINGERPRINT: fingerprint,
            C.AB_ATTR_CONTRACT_FINGERPRINT: exp.contract_fingerprint(ledger_run.contract),
            C.AB_ATTR_BRANCH_BASE_REF: ledger_run.branch_base_ref,
            C.AB_ATTR_LEDGER_PATH: str(ledger_run.ledger_path),
            C.AB_ATTR_LEDGER_ROOT: ledger_run.ledger_root,
            C.AB_ATTR_EVALUATED_AT: ledger_run.evaluated_at,
        }
        run = Run(
            source_id=self.source_id,
            run_key=run_key,
            workflow=C.RUN_WORKFLOW_AUTO_BUILD,
            agents=agents,
            subjects=(Subject(C.SUBJECT_TASK, ledger_run.feature_id),),
            outcome=ledger_run.outcome,
            expectations=tuple(expectations),
            observations=tuple(observations),
            attributes=attributes,
        )
        return run, ledger_run


def _state_of(row: "exp.ResultRow") -> ExpectationState:
    """A result the ledger marks waived keeps the state the contract
    defines for it (plan D37); every other result takes ``normalize_state``'s
    value, which is already on the row."""
    if row.waived:
        return ExpectationState.WAIVED
    return ExpectationState(row.state)
