# session_analytics.ingest.pipeline — orchestrates source → store.
#
# discover() (cheap) → incremental gate → load() (full parse) → idempotent
# upsert → record ingest_state. Copilot-agnostic: it iterates whatever
# record sources (#583; a legacy adapter is wrapped as one) are registered
# and selected. Each ``AgentRecord`` a source yields is turned back into
# the legacy ``RawSession`` the store writes (``compat.to_raw_session``),
# and the record itself is stored as agent_record + agent_step rows;
# lineage detection runs only for a record that declares
# ``capabilities.turn_identity`` True (rule 5).
#
# Per-project privacy (session-analytics-privacy-granularity): ``projects``/
# ``project_id_rules`` (from config.py) resolve a per-session redaction
# override or a hard ingest opt-out via a ProjectKeyResolver, and
# ``cli_redaction_override`` carries the CLI's raw --redact value so it can
# win over both without being conflated with the global default. All three
# are optional/defaulted — every pre-existing caller keeps working unchanged.

from __future__ import annotations

import dataclasses
import json
import logging
import os
import stat
from dataclasses import dataclass, field
from pathlib import Path
from typing import Mapping, Optional, Sequence

from agentic_records import compat
from agentic_records.model import AgentRecord, Run

from .. import constants as C
from .. import identity as IDENT
from .. import threads
from ..activity import ensure_activity
from ..config import AnalyticsConfig, PricingConfig, ProjectIdRule, ProjectOverride
from ..cost import UnpricedStats
from ..registry import get_adapter, named_source, selected_ids, usable_source
from ..relational import runs as runs_store
from ..relational import store
from ..heartbeat import ingest_heartbeats
from ..relational.db import (
    SQLITE_MEMORY,
    SQLITE_MODE_RW,
    SQLITE_PREFIX,
    Database,
    apply_ddl,
    is_sqlite_dsn,
    sqlite_target,
)
from . import incremental, redaction, run_guard, scrub
from ..contracts import SessionRef
from .project_key import ProjectKeyResolver
from .selection import DISCOVER_LIST_CAP, IngestSelection, describe

_log = logging.getLogger(__name__)


@dataclass
class IngestStats:
    sessions_ingested: int = 0
    sessions_skipped: int = 0
    turns: int = 0
    tool_calls: int = 0
    errors: int = 0
    per_copilot: dict = field(default_factory=dict)
    unpriced_models: dict = field(default_factory=dict)  # E5: model -> turn count
    sessions_opted_out: int = 0
    per_project_opt_out: dict = field(default_factory=dict)  # project key -> count
    heartbeats_ingested: int = 0  # Slice B1 (#187): local_heartbeat upserts
    sessions_not_selected: int = 0  # discovered but outside the selection
    runs_ingested: int = 0  # Runs stored in the run tables (#583)
    records_skipped: int = 0  # yielded items of an unknown type (#583)
    sessions_unplaced_withheld: int = 0  # native records with no project, withheld (see _UnplacedPolicy)
    per_unplaced_source: dict = field(default_factory=dict)  # source id -> count withheld
    records_refused: int = 0  # records with a step seq beyond 64 bits (not storable)
    values_dropped: int = 0  # integers beyond 64 bits dropped to unknown
    text_replaced: int = 0  # lone surrogates replaced with U+FFFD
    nul_replaced: int = 0  # NUL characters replaced with U+FFFD
    observations_refused: int = 0  # observations a yielded Run may not carry
    runs_refused: int = 0  # Runs a source yielded that it may not store (owner, or unstorable)

    def as_dict(self) -> dict:
        return {
            "sessions_ingested": self.sessions_ingested,
            "sessions_skipped": self.sessions_skipped,
            "turns": self.turns,
            "tool_calls": self.tool_calls,
            "errors": self.errors,
            "per_copilot": self.per_copilot,
            "unpriced_models": self.unpriced_models,
            "sessions_opted_out": self.sessions_opted_out,
            "per_project_opt_out": self.per_project_opt_out,
            "heartbeats_ingested": self.heartbeats_ingested,
            "sessions_not_selected": self.sessions_not_selected,
            "runs_ingested": self.runs_ingested,
            "records_skipped": self.records_skipped,
            "sessions_unplaced_withheld": self.sessions_unplaced_withheld,
            "per_unplaced_source": self.per_unplaced_source,
            "records_refused": self.records_refused,
            "values_dropped": self.values_dropped,
            "text_replaced": self.text_replaced,
            "nul_replaced": self.nul_replaced,
            "runs_refused": self.runs_refused,
            "observations_refused": self.observations_refused,
        }


class _UnplacedPolicy:
    """How a NATIVE record with no project is treated: never more leniently
    than the strictest project (FAIL CLOSED).

    A record whose project cannot be established cannot be told apart from
    one of any configured project, so its redaction mode is the strictest of
    the global mode and every project override's (an explicit CLI mode, which
    wins over a project's for a known project too, replaces that fold), and
    it is not stored at all when any project is configured ``ingest: off``.
    The legacy adapters are not held to this: their sessions with no project
    keep the global mode, as they always had."""

    def __init__(
        self,
        projects: Mapping[str, ProjectOverride],
        redaction_mode: str,
        cli_redaction_override: Optional[str],
    ) -> None:
        self.mode, self.withhold = redaction.unplaced_rule(projects, redaction_mode, cli_redaction_override)

    def applies(self, source: object, project_path: Optional[str]) -> bool:
        return not project_path and not isinstance(source, compat.LegacyAdapterSource)


def configured_options(cfg: AnalyticsConfig, *, developer_id: Optional[str] = None) -> dict:
    """The configuration every ingest entry point passes to ``ingest()``.

    The redaction mode, per-project overrides and opt-outs, project-id rules,
    pricing and developer id, resolved from ``cfg``. The CLI, ``watch``,
    Studio's pipeline step and quickstart all build their call from this, so
    no entry point falls back to the defaults below (#473: Studio and
    quickstart did, and stored code-mode previews for projects configured
    metadata-only or ``ingest: "off"``). ``developer_id`` is the CLI's
    flag-derived id; without one it is derived from env and config.
    """
    if developer_id is None:
        developer_id = IDENT.derive_developer_id(
            cli_value=None,
            env_value=cfg.developer_id_env,
            config_value=cfg.developer_id_cfg,
        ).id
    return {
        "developer_id": developer_id,
        "redaction_mode": cfg.redaction_mode,
        "pricing": cfg.pricing,
        "projects": cfg.projects,
        "project_id_rules": cfg.project_id_rules,
    }


def ingest(
    *,
    dsn: str,
    copilots: Optional[Sequence[str]] = None,
    root: Optional[Path] = None,
    developer_id: str = C.DEFAULT_DEVELOPER_ID,
    redaction_mode: str = C.REDACT_CODE,
    full: bool = False,
    pricing: Optional[PricingConfig] = None,
    cli_redaction_override: Optional[str] = None,
    projects: Optional[Mapping[str, ProjectOverride]] = None,
    project_id_rules: Optional[Sequence[ProjectIdRule]] = None,
    heartbeat_cwd: Optional[Path] = None,
    selection: Optional[IngestSelection] = None,
    idle_cutoff_seconds: Optional[int] = None,
) -> IngestStats:
    """Run ingestion for the selected copilots into ``dsn``.

    ``idle_cutoff_seconds`` is the cutoff active time is stored at (#422);
    a server passes the one it reads sessions at, and None reads the
    configured one.

    ``copilots`` defaults to every registered adapter. ``root`` overrides the
    configured source root for ALL selected copilots (mainly for tests /
    fixtures); pass ``None`` to use each adapter's configured default.

    ``pricing`` (E5) is the price table to cost turns with at ingest; the
    default ``None`` leaves every ``cost_usd`` NULL (regression-safe — same
    as before E5). Callers that want cost computed pass ``cfg.pricing`` from
    ``load_config()``. A turn whose (known) model has no matching price is
    tallied in ``stats.unpriced_models`` and logged once per run — cost is
    never silently 0.

    ``cli_redaction_override``, ``projects``, ``project_id_rules`` (session-
    analytics-privacy-granularity): per-session redaction/opt-out. All
    default to ``None`` so pre-existing callers are unaffected. Precedence
    for the effective redaction mode is CLI-explicit > per-project >
    ``redaction_mode`` (the global default); a project with ``ingest="off"``
    is a HARD boundary — nothing is written for it, not even incremental
    bookkeeping — and that boundary is checked BEFORE redaction precedence,
    so it cannot be overridden by ``cli_redaction_override``.

    ``selection`` narrows WHICH discovered sessions are loaded (modified
    since, newest N, an explicit pick) before the incremental gate and
    before any transcript is parsed; ``None`` loads everything found.
    """
    selected = selected_ids(copilots)
    selection = selection or IngestSelection()
    stats = IngestStats()
    unpriced_models = UnpricedStats()
    projects = projects or {}
    unplaced_policy = _UnplacedPolicy(projects, redaction_mode, cli_redaction_override)
    refused_runs: dict[str, int] = {}
    resolver = ProjectKeyResolver(project_id_rules or ())
    skipped_types: set[str] = set()

    db = Database.connect(dsn)
    try:
        apply_ddl(db)
        # Slice B1 (#187): the developer registry row exists before any
        # session stamps reference the id (idempotent; both dialects) and is
        # COMMITTED independently of session work — an all-skipped
        # incremental run (the steady state of `watch` and of any pre-B1
        # database) must still persist it, and holding the INSERT open would
        # pin a SQLite write lock for the whole run (PR #188 review F1/F2).
        # Registration is deliberately global, not per-project: it runs
        # before the per-project INGEST_OFF boundary because the row carries
        # no project data — only the id the user's own sessions are stamped
        # with (review note 10).
        store.upsert_developer(db, developer_id)
        db.commit()
        for copilot in selected:
            # A source the caller named must work; one that is merely among
            # "everything" is skipped, logged.
            source = named_source(copilot) if copilots else usable_source(copilot)
            if source is None:
                continue  # an unusable entry-point source: logged, the rest go on
            # Slice B1 (#187): sweep heartbeats for pi projects — BEFORE the
            # session loop, so an in-flight project with no ingestable
            # session (the defining B1 case) still lands in local_heartbeat.
            # The sweep honors the per-project INGEST_OFF hard boundary with
            # the SAME projects+resolver the session path uses (review F1),
            # commits its own work, and never raises — a bad file or a DB
            # error on one root warns and skips. `heartbeat_cwd` is
            # injectable so tests stay hermetic when the process cwd itself
            # is a Pi project (review F4); production callers leave it None.
            if copilot == C.COPILOT_PI:
                adapter = get_adapter(copilot)
                if hasattr(adapter, "resolve_root"):
                    stats.heartbeats_ingested += ingest_heartbeats(
                        db,
                        developer_id,
                        base=adapter.resolve_root(root),
                        cwd=heartbeat_cwd if heartbeat_cwd is not None else Path.cwd(),
                        projects=projects,
                        resolver=resolver,
                    )
                else:
                    _log.debug(
                        "pi adapter lacks resolve_root — heartbeat sweep skipped"
                    )
            c_ingested = c_skipped = 0
            tally = scrub.Tally()
            originals: dict[int, SessionRef] = {}
            found = _discover(source, root, tally, originals)
            stats.text_replaced += tally.surrogates
            stats.nul_replaced += tally.nuls
            shared = incremental.shared_files(found)
            refs = selection.apply(found)
            stats.sessions_not_selected += len(found) - len(refs)
            native = not isinstance(source, compat.LegacyAdapterSource)
            for ref in refs:
                if not incremental.should_ingest(db, ref, full=full, shared=shared):
                    c_skipped += 1
                    stats.sessions_skipped += 1
                    continue
                stored: list[tuple[AgentRecord, int]] = []
                stored_modes: list[str] = []
                opted_out = False
                ref_runs: list[Run] = []
                # The source is handed the ref it yielded, not the cleaned copy
                # the store and the bookmark use.
                for item in source.load(compat.to_record_ref(originals.get(id(ref), ref))):
                    if isinstance(item, Run):
                        # Held until the whole ref is seen: a run names its
                        # sessions, so one opted-out record keeps it unwritten.
                        ref_runs.append(item)
                        continue
                    if not isinstance(item, AgentRecord):
                        # Counted, never silently dropped.
                        stats.records_skipped += 1
                        skipped_types.add(type(item).__name__)
                        continue
                    if native:
                        # What cannot be stored is replaced or refused before
                        # anything else sees the record.
                        tally = scrub.Tally()
                        item = scrub.clean_record(item, tally)
                        stats.text_replaced += tally.surrogates
                        stats.nul_replaced += tally.nuls
                        stats.values_dropped += tally.dropped
                        if item is None:
                            stats.records_refused += 1
                            continue
                    raw = compat.to_raw_session(item)

                    # The project's entries under both of its keys, the
                    # stricter setting holding (#477).
                    override = resolver.override(projects, raw.project_path)

                    # Hard privacy boundary (FR-4): opt-out is checked BEFORE
                    # redaction precedence and is never overridable, including
                    # by an explicit cli_redaction_override — write NOTHING
                    # for this session, not even the incremental bookkeeping
                    # row.
                    if override is not None and override.ingest == C.INGEST_OFF:
                        opted_out = True
                        stats.sessions_opted_out += 1
                        # Counted under the key the opt-out is filed under.
                        opted_out_key = next(
                            key for key in resolver.entry_keys(projects, raw.project_path)
                            if projects[key].ingest == C.INGEST_OFF
                        )
                        stats.per_project_opt_out[opted_out_key] = (
                            stats.per_project_opt_out.get(opted_out_key, 0) + 1
                        )
                        continue

                    unplaced = unplaced_policy.applies(source, raw.project_path)
                    if unplaced and unplaced_policy.withhold:
                        # No project can be established and a project is
                        # opted out: this record may be that project's.
                        opted_out = True
                        stats.sessions_unplaced_withheld += 1
                        stats.per_unplaced_source[copilot] = (
                            stats.per_unplaced_source.get(copilot, 0) + 1
                        )
                        continue

                    if cli_redaction_override is not None:
                        session_redaction = cli_redaction_override
                    elif unplaced:
                        session_redaction = unplaced_policy.mode
                    elif override is not None and override.redaction_mode is not None:
                        session_redaction = override.redaction_mode
                    else:
                        session_redaction = redaction_mode
                    stored_modes.append(session_redaction)

                    session_pk = store.upsert_session(
                        db,
                        raw,
                        developer_id=developer_id,
                        redaction_mode=session_redaction,
                        pricing=pricing,
                        unpriced=unpriced_models,
                        commit=False,
                    )
                    # FU-1: persist RawSession.metadata (adapter-neutral) —
                    # the subsequent db.commit() persists it with the session.
                    store.upsert_session_metadata(
                        db, session_pk, _metadata_for_store(source, raw.metadata, session_redaction)
                    )
                    # #583: every step, redacted under the same mode, in the
                    # same transaction (committed with the metadata below).
                    store.upsert_agent_record(db, session_pk, item, session_redaction)
                    stored.append((item, session_pk))
                    c_ingested += 1
                    stats.sessions_ingested += 1
                    stats.turns += len(raw.turns)
                    stats.tool_calls += sum(len(t.tool_calls) for t in raw.turns)
                    stats.errors += sum(
                        1 for t in raw.turns for tc in t.tool_calls if tc.result_is_error
                    )
                if not opted_out:
                    # Committed with the ref, with the sessions it names. A
                    # ref that yields only Runs has no project to opt out by.
                    # Its runs' text is redacted under the strictest mode its
                    # sessions were stored under, else the unplaced mode.
                    run_mode = unplaced_policy.mode
                    if stored_modes:
                        run_mode = stored_modes[0]
                        for mode in stored_modes[1:]:
                            run_mode = redaction.stricter_mode(run_mode, mode)
                    for run in ref_runs:
                        if not run_guard.owns(copilot, run) or not run_guard.storable(run):
                            stats.runs_refused += 1
                            refused_runs.setdefault(copilot, 0)
                            refused_runs[copilot] += 1
                            continue
                        tally = scrub.Tally()
                        run = scrub.clean(run, tally)
                        stats.text_replaced += tally.surrogates
                        stats.nul_replaced += tally.nuls
                        run, dropped = run_guard.only_own_and_stored(db, run_guard.redact_run(run, run_mode))
                        stats.observations_refused += dropped
                        runs_store.upsert_run(db, run)
                        stats.runs_ingested += 1
                    incremental.record_ingested(db, ref, shared)
                db.commit()
                for record, session_pk in stored:
                    _detect_lineage(db, record, session_pk, ref)
            stats.per_copilot[copilot] = {
                "ingested": c_ingested,
                "skipped": c_skipped,
            }
            _log.info(
                "ingest %s: %d ingested, %d skipped", copilot, c_ingested, c_skipped
            )
        ensure_activity(db, idle_cutoff_seconds)
        if stats.records_skipped:
            _log.warning(
                "ingest: %d yielded item(s) that are not agent records were "
                "skipped (not stored): %s",
                stats.records_skipped, sorted(skipped_types),
            )
        stats.unpriced_models = dict(unpriced_models.counts)
        if unpriced_models.counts:
            _log.warning(
                "ingest: %d turn(s) across %d unpriced model(s) — cost_usd left "
                "NULL for: %s",
                unpriced_models.total_turns,
                len(unpriced_models.counts),
                sorted(unpriced_models.counts),
            )
        for source_id, count in sorted(stats.per_unplaced_source.items()):
            _log.warning(
                "ingest: %d record(s) of source %s withheld: no project could be "
                "established and a project is configured ingest off",
                count, source_id,
            )
        if stats.observations_refused:
            _log.warning(
                "ingest: %d observation(s) carried by a yielded run dropped: not about the run "
                "itself or a record in the store", stats.observations_refused,
            )
        for source_id, count in sorted(refused_runs.items()):
            _log.warning(
                "ingest: %d run(s) yielded by source %s skipped: not a run it may store",
                count, source_id,
            )
        if (stats.records_refused or stats.values_dropped or stats.text_replaced
                or stats.nul_replaced):
            _log.warning(
                "ingest: %d record(s) refused (a step seq beyond 64 bits), %d integer(s) "
                "beyond 64 bits dropped, %d lone surrogate(s) replaced with U+FFFD, %d NUL(s) "
                "replaced",
                stats.records_refused, stats.values_dropped, stats.text_replaced, stats.nul_replaced,
            )
        if stats.sessions_opted_out:
            _log.warning(
                "ingest: %d session(s) opted out across %d project(s): %s",
                stats.sessions_opted_out,
                len(stats.per_project_opt_out),
                stats.per_project_opt_out,
            )
    except Exception:
        db.rollback()
        raise
    finally:
        db.close()
    return stats


def _metadata_for_store(source: object, metadata: Mapping, mode: str) -> Mapping:
    """``raw.metadata`` as it may be stored. The legacy adapters' metadata was
    redacted by the adapter; any other source's is not, so every value of it
    passes through the session's redaction here (rule 7). Which case it is
    comes from the source the record was loaded from, never from the record's
    own attributes, which a source sets."""
    if isinstance(source, compat.LegacyAdapterSource):
        return metadata
    return {
        key: value if value is None or isinstance(value, (bool, int, float))
        else redaction.redact_text(
            value if isinstance(value, str) else json.dumps(value, sort_keys=True, default=str), mode)
        for key, value in metadata.items()
    }


def _discover(
    source, root: Optional[Path], tally: Optional[scrub.Tally] = None,
    originals: Optional[dict[int, SessionRef]] = None,
) -> list[SessionRef]:
    """The source's refs as the legacy refs selection, the incremental
    gate and ``describe`` work on. A native source's native ids are made
    storable text as its records' are (the id is written to the bookmark);
    its file paths stay as they are, because they are what ``load`` opens, and
    the bookmark writes their storable form. ``originals``, when given,
    receives ``id(cleaned ref) -> the ref as the source yielded it``, which is
    what ``load`` is handed."""
    refs = [compat.to_session_ref(ref) for ref in source.discover(root)]
    if isinstance(source, compat.LegacyAdapterSource):
        return refs
    tally = tally if tally is not None else scrub.Tally()
    cleaned = []
    for ref in refs:
        clean_ref = dataclasses.replace(
            ref, native_session_id=scrub.clean_text(ref.native_session_id, tally))
        if originals is not None:
            originals[id(clean_ref)] = ref
        cleaned.append(clean_ref)
    return cleaned


def _detect_lineage(db: Database, record: AgentRecord, session_pk: int, ref: SessionRef) -> None:
    """A6: lineage for a session just written — only for a record whose
    source declares a stable per-turn identity (rule 5, defect 1 of #583:
    another source's files are not Claude Code transcripts). Detection
    is per session and probes the turn-uuid index, so a session that
    collides with nothing costs one indexed lookup. Never fatal: a thread
    is an observation about ingested data, and failing to draw one must
    not lose the ingest that produced it."""
    if record.capabilities.turn_identity is not True:
        return
    try:
        threads.detect_for_session(
            db,
            copilot=record.source_id,
            native_session_id=record.native_id,
            session_ref=session_pk,
            source_files=ref.source_files,
        )
    except Exception:  # noqa: BLE001 — see above
        _log.warning(
            "thread detection failed for %s/%s; the session is "
            "ingested and lineage can be rebuilt with "
            "`session-analytics threads --backfill`",
            record.source_id, record.native_id, exc_info=True,
        )
        db.rollback()


def _holds_nothing_yet(dsn: str) -> bool:
    """Whether ``dsn`` is a SQLite store that certainly has no session: its
    file does not exist or has 0 bytes, or it is in memory, where every open
    starts a new one. Any other store has to be asked."""
    if not is_sqlite_dsn(dsn):
        return False
    target = sqlite_target(dsn)
    if target == SQLITE_MEMORY:
        return True
    try:
        found = os.stat(target)
    except FileNotFoundError:
        return True
    except OSError:
        return False  # the open says what is wrong
    return stat.S_ISREG(found.st_mode) and found.st_size == 0


def discover_sessions(
    *,
    dsn: str,
    copilots: Optional[Sequence[str]] = None,
    root: Optional[Path] = None,
    selection: Optional[IngestSelection] = None,
    create: bool = True,
) -> dict:
    """What "Load sessions" WOULD read, so a person can choose first.

    Every discovered session under the selection, newest first, each with
    its size and whether the store already has it up to date (the same
    gate the load uses). Nothing is parsed. The list is capped at
    DISCOVER_LIST_CAP rows; ``total`` and ``total_bytes`` cover them all.

    ``create=False`` is for a page that only looks: the store is neither
    created nor given the schema. A SQLite file that is absent or empty lists
    everything as not loaded, and any other store that cannot be read raises.
    """
    selected = selected_ids(copilots)
    selection = selection or IngestSelection()
    rows: list[dict] = []
    if not create and _holds_nothing_yet(dsn):
        # Compare against an empty store in memory, which may be given the
        # schema: nothing is opened or written at the path.
        dsn, create = SQLITE_PREFIX, True
    db = Database.connect(dsn, sqlite_mode="" if create else SQLITE_MODE_RW)
    try:
        if create:
            apply_ddl(db)
        # The store's own row id, so a loaded row can link to its session
        # page — the load table otherwise dead-ends at "loaded" and the
        # session is lost to the person who just loaded it.
        store_ids = {
            (str(copilot), str(session_id)): int(row_id)
            for row_id, copilot, session_id in db.query(
                "SELECT id, copilot, session_id FROM copilot_session"
            )
        }
        for copilot in selected:
            source = named_source(copilot) if copilots else usable_source(copilot)
            if source is None:
                continue
            found = _discover(source, root)
            shared = incremental.shared_files(found)
            for ref in selection.apply(found):
                row = describe(ref)
                row["loaded"] = not incremental.should_ingest(db, ref, full=False, shared=shared)
                row["store_id"] = (
                    store_ids.get((copilot, str(row["session_id"])))
                    if row["loaded"] else None
                )
                rows.append(row)
    finally:
        db.close()
    rows.sort(key=lambda r: r["modified_epoch"], reverse=True)
    return {
        "sessions": rows[:DISCOVER_LIST_CAP],
        "total": len(rows),
        "total_bytes": sum(r["bytes"] for r in rows),
        "new": sum(1 for r in rows if not r["loaded"]),
        "new_bytes": sum(r["bytes"] for r in rows if not r["loaded"]),
        "cap": DISCOVER_LIST_CAP,
    }
