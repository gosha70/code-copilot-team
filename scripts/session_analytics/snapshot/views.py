# session_analytics.snapshot.views — what each view may put in the file (#571).
#
# A view calls the function Studio's API calls, then ``pick`` copies the
# fields listed here. The file can be forwarded to anyone, so the lists are
# the whole of what may leave: a field Studio gains later stays out until it
# is added here (FR-010).

from __future__ import annotations

import os
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Any, Mapping, Optional

from .. import constants as C
from ..ingest.redaction import OutboundPolicy, safe_error_type
from ..relational.db import Database


class SnapshotError(Exception):
    """The snapshot cannot be made. The message goes to the terminal, never
    into a file."""


# ── the copy ────────────────────────────────────────────────────────────

@dataclass(frozen=True)
class Opt:
    """A listed field a payload may lack."""

    spec: Any


@dataclass(frozen=True)
class Each:
    """A mapping whose keys are data (arms, tasks): each value by ``spec``."""

    spec: Any


class DataKeys(dict):
    """A mapping produced from ``Each``: its keys are data labels, never
    schema keys, so the snapshot scrub treats them like values."""


#: A scalar, or a list of scalars. Anything nested must be listed itself.
LEAF = object()
_SCALARS = (str, int, float, bool, type(None))


def pick(value: Any, spec: Any, at: str = "") -> Any:
    """The listed fields of ``value``, and nothing else. A listed field that
    is missing, or that is nested where a scalar is listed, is an error: the
    payload changed, and the list has to be looked at again."""
    if spec is LEAF:
        if isinstance(value, (list, tuple)) and all(isinstance(v, _SCALARS) for v in value):
            return list(value)
        if isinstance(value, _SCALARS):
            return value
        raise SnapshotError(f"{at or 'the payload'} is not a plain value")
    if value is None:
        return None
    if isinstance(spec, list):
        return [pick(v, spec[0], f"{at}[]") for v in value]
    if isinstance(spec, Each):
        return DataKeys({str(k): pick(v, spec.spec, f"{at}.*") for k, v in value.items()})
    out: dict[str, Any] = {}
    for name, sub in spec.items():
        optional = isinstance(sub, Opt)
        if name not in value:
            if optional:
                continue
            raise SnapshotError(f"{at}.{name} is missing from the payload".lstrip("."))
        out[name] = pick(value[name], sub.spec if optional else sub, f"{at}.{name}".lstrip("."))
    return out


def _leaves(*names: str) -> dict[str, Any]:
    return {name: LEAF for name in names}


@dataclass(frozen=True)
class Options:
    id: Optional[str] = None
    limit: int = C.SEARCH_DEFAULT_LIMIT
    with_text: bool = False


@dataclass
class View:
    data: dict[str, Any]
    #: Sessions left out because their project opted out.
    left_out: int = 0


# ── sessions ────────────────────────────────────────────────────────────

SESSION = {
    **_leaves(
        "id", "copilot", "project_path", "model", "phase", "turn_count", "tool_call_count",
        "error_count", "started_at", "ended_at", "duration_seconds", "active_seconds", "cost_usd",
        "cli_version", "cct_version", "harness_mixed",
    ),
    "cost_coverage": _leaves("priced_turns", "priceable_turns", "complete"),
}
TOOL_CALL = _leaves("sequence_num", "tool_name", "has_result", "status", "is_error", "output_length", "duration_seconds")
TURN = {
    **_leaves(
        "sequence_num", "role", "timestamp", "latency_seconds", "is_sidechain", "sentiment",
        "interaction_quality",
    ),
    "tool_calls": [TOOL_CALL],
}
SESSION_DETAIL = {
    **SESSION,
    "latency": _leaves("measured_turns", "p50", "p90", "max"),
    "turns": [TURN],
    "tool_usage": [_leaves("tool", "count")],
    "errors": [_leaves("error_type", "tool_name")],
}


def _row_id(value: str) -> int:
    try:
        return int(value)
    except ValueError:
        raise SnapshotError(f"no session {value!r}: --id takes the number the Sessions page shows") from None


def sessions(db: Database, cfg: Any, policy: OutboundPolicy, opts: Options, now: datetime) -> View:
    from ..mcp import tools

    cutoff = cfg.idle_cutoff_seconds
    if opts.id is not None:
        sid = _row_id(opts.id)
        payload = tools.get_session_details(db, sid, idle_cutoff_seconds=cutoff)
        if "error" in payload:
            raise SnapshotError(f"no session {sid}")
        if not policy.keeps(sid):
            raise SnapshotError(f"session {sid} belongs to a project that is opted out")
        for err in payload["errors"]:
            # Under `none` the stored type is the error's first line (FR-013).
            err["error_type"] = safe_error_type(err["error_type"] or "", C.REDACT_METADATA_ONLY)
        session = pick(payload, SESSION_DETAIL)
        if opts.with_text:
            for turn, source in zip(session["turns"], payload["turns"]):
                turn["content_preview"] = policy.text(sid, source["content_preview"])
        return View({"session": session})

    total = tools.count_sessions(db, noise=cfg.noise)
    # The policy is applied to rows, so with a project opted out every row is
    # read before the limit, or the list would come up short.
    rows = tools.search_sessions(
        db, limit=total if policy.skip_ids else opts.limit, noise=cfg.noise, idle_cutoff_seconds=cutoff,
    )
    kept = [r for r in rows if policy.keeps(r["id"])]
    left_out = len(rows) - len(kept)
    listed = kept[: opts.limit]
    return View(
        {"sessions": pick(listed, [SESSION]), "shown": len(listed), "total": total - left_out},
        left_out=left_out,
    )


# ── auto-build runs ─────────────────────────────────────────────────────
# Recorded error text is in none of these (FR-014): the detail of a stop, of
# an event, of a probe or of a fallback, the triage report, and a verdict's
# note.

RUN = {
    **_leaves("key", "feature_id", "profile", "backend", "branch", "status", "outcome", "concluded",
              "started_at", "updated_at", "elapsed_sec", "escalations"),
    "disposition": _leaves("reason", "phase"),
    "earlier_terminations": [_leaves("reason", "phase", "created")],
    "caps": _leaves("phases", "fix_sessions_per_phase", "wall_clock_sec", "cost_usd"),
    "cost": _leaves("metered_usd", "estimated_usd"),
    "phases": {
        **_leaves("planned", "done", "current"),
        "items": [_leaves("n", "title", "status", "rounds", "review_verdict", "fix_sessions", "commits")],
    },
    "verifiers": {
        "admission_mapped": LEAF,
        "results": {**_leaves("green", "total"), "frs": [_leaves("fr", "green")]},
    },
    "pr": _leaves("number", "url"),
    "verdict": _leaves("verdict", "set_at"),
}
RUN_DETAIL = {**RUN, "events": [_leaves("ts", "event")]}
RUN_SUMMARY = {
    **_leaves("total", "live", "no_outcome", "unlabelled"), "by_outcome": Each(LEAF), "by_verdict": Each(LEAF),
}


def _refuse_opted_out_ledgers(cfg: Any, root: Any) -> None:
    from ..ingest.project_key import ProjectKeyResolver
    from ..ingest.redaction import current_mode

    if not cfg.projects:
        return
    override = ProjectKeyResolver(cfg.project_id_rules).override(cfg.projects, str(root))
    if current_mode(cfg, override)[1]:
        raise SnapshotError("the project that holds the run ledgers is opted out")


def _resolved_ledger_paths(root: Path) -> list[Path]:
    """The configured ledger root and every ledger directory the runs
    scanner reads, resolved through any directory symlink."""
    paths = [root if root.is_dir() else root.parent]
    for sub in C.AUTO_BUILD_SUBDIRS:
        base = root / sub
        if not base.is_dir():
            continue
        try:
            entries = list(base.iterdir())
        except OSError:
            continue
        for ledger in entries:
            if ledger.is_dir():
                paths.append(Path(os.path.realpath(ledger)))
    return paths


def runs(db: Database, cfg: Any, policy: OutboundPolicy, opts: Options, now: datetime) -> View:
    from ..api import auto_build

    root = auto_build.resolve_root(cfg.auto_build)
    for ledger_path in _resolved_ledger_paths(root):
        _refuse_opted_out_ledgers(cfg, ledger_path)
    if opts.id is not None:
        payload = auto_build.run_detail(db, cfg.auto_build, opts.id, now=now)
        if payload is None:
            raise SnapshotError(f"no auto-build run {opts.id!r}")
        return View({"run": _https_pr(pick(payload, RUN_DETAIL))})
    payload = auto_build.list_runs(db, cfg.auto_build, now=now)
    return View({
        "runs": [_https_pr(r) for r in pick(payload["runs"], [RUN])],
        "summary": pick(payload["summary"], RUN_SUMMARY),
    })


def _https_pr(run: dict[str, Any]) -> dict[str, Any]:
    url = (run["pr"] or {}).get("url")
    if url and not str(url).startswith("https://"):
        run["pr"]["url"] = None
    return run


# ── benchmark ───────────────────────────────────────────────────────────

BENCHMARK = {
    **_leaves("sessions_total", "sessions_linked", "sessions_unlinked", "distinct_benchmark_attempts"),
    "by_result": [_leaves("result", "attempts", "linked_sessions", "total_cost_usd", "avg_duration_seconds")],
}


def benchmark(db: Database, cfg: Any, policy: OutboundPolicy, opts: Options, now: datetime) -> View:
    from ..api import dashboard

    if opts.id is not None:
        raise SnapshotError("the benchmark view takes no --id")
    # By session, not project path: a session with no project can be opted
    # out too. Row ids are integers, so they are written into the SQL.
    ids = ", ".join(str(int(i)) for i in sorted(policy.skip_ids))
    outbound = (f"s.id NOT IN ({ids})", ()) if ids else ("1=1", ())
    payload = {
        **dashboard.benchmark_correlation(db, noise=cfg.noise, outbound_filter=outbound),
        **dashboard.benchmark_outcomes(db, outbound_filter=outbound),
    }
    return View(pick(payload, BENCHMARK), left_out=len(policy.skip_ids))


# ── routing evidence and calibration ────────────────────────────────────
# A model's endpoint is left out of its identity, since it can name a private
# gateway. So is an invalid set's detail.

EVIDENCE_SET = {
    "state": LEAF,
    **{name: Opt(LEAF) for name in (
        "set_id", "registry_digest", "preset_digest", "task_set_revision", "toolchain_digest", "tasks",
        "arms", "pareto_status", "record_count", "label", "code", "artifact",
    )},
}
_EVALUATION = _leaves(
    "present", "stale", "stale_reasons", "agreement", "compared", "evaluated", "refused", "unresolved_tier",
    "unevaluable", "false_downgrades", "false_downgrade_rate", "floor_violations",
)
CALIBRATION = {
    **_leaves("state", "reason"),
    "report": {
        **_leaves("corpus_id", "policy_id", "calibrated"),
        "corpus": _leaves("sets", "invalid_sets", "labeled_tasks"),
        "gates": [_leaves("id", "status", "measured", "threshold", "reason")],
    },
    "evaluation": _EVALUATION,
    "policy": _leaves(
        "feature_vocabulary", "k", "k_min", "distance_metric", "vote_epsilon", "normalization", "tier_floor",
        "policy_source_digest", "repo_policy_digest", "max_false_downgrade_rate",
    ),
}
_ARM = {
    "quality": LEAF,
    "cost": {**_leaves("status", "value"), "reason": Opt(LEAF)},
    "metrics": Each(LEAF),
    "tasks": Each({**_leaves("quality", "cost"), "per_trial": Opt([_leaves("trial", "quality", "cost")])}),
}
REPORT = {
    **_leaves("quality_fn", "cost_basis", "components_included", "schema_version"),
    "arms": Each(_ARM),
    "pareto": {"status": LEAF, "reason": Opt(LEAF), "frontier": Opt([_leaves("arm", "quality", "cost")])},
    "fingerprint": {
        **_leaves("registry_digest", "preset_digest", "task_set_revision", "toolchain_digest"),
        "execution_identity": [{name: Opt(LEAF) for name in (
            "profile_id", "provider", "backend", "requested_model", "effective_model", "tool_profile")}],
    },
}
RECOMMENDATION = {
    **_leaves("task_id", "outcome"),
    "suggested": _leaves("profile_id", "arm"),
    "oracle_ceiling": _leaves("quality", "cost"),
    "divergence": Each(_leaves("quality_delta", "cost_delta", "cost_basis")),
    "confidence": {"grade": LEAF, "basis": _leaves("trials", "agreement", "components_included")},
    "actual": {"per_trial": [_leaves("trial", "chain", "delegated", "reconciled")]},
}


def routing(db: Database, cfg: Any, policy: OutboundPolicy, opts: Options, now: datetime) -> View:
    from .. import routing_calibration, routing_evidence

    entries = routing_evidence.load_evidence_sets(cfg.routing_evidence_roots)
    if opts.id is not None:
        loaded = routing_evidence.find_evidence_set(entries, opts.id)
        if loaded is None:
            raise SnapshotError(f"no routing evidence set {opts.id!r}")
        detail = routing_evidence.evidence_detail(loaded)
        recs = routing_evidence.recommendations_payload(loaded)
        return View({
            "set_id": detail["set_id"],
            "record_count": detail["record_count"],
            "report": pick(detail["report"], REPORT),
            "recommendations": pick(recs["recommendations"], [RECOMMENDATION]),
        })
    return View({
        "sets": pick(routing_evidence.evidence_index(entries)["sets"], [EVIDENCE_SET]),
        "calibration": pick(routing_calibration.calibration_payload(entries, cfg), CALIBRATION),
    })


VIEWS = {
    C.SNAPSHOT_SESSIONS: sessions,
    C.SNAPSHOT_RUNS: runs,
    C.SNAPSHOT_ROUTING: routing,
    C.SNAPSHOT_BENCHMARK: benchmark,
}
