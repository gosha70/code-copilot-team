"""Scheduled, capped refresh of routing calibration and benchmark evidence (#574).

One one-shot command — ``cct refresh`` — over one operator config file
(``refresh.json`` in the CCT home). It never runs a daemon and never
starts work the existing systems do not own: routing evaluation is
``benchmark_runner.routing_eval``'s ``publish_evidence_set``, calibration
is ``session_analytics.routing_calibration.run_evaluation``, benchmark
subsets are ``benchmark_runner.run_benchmark`` and ingestion is
``session_analytics.correlate``. This module owns config validation,
cadence/state, single-flight locking, cap accounting and partial
recording.

Evidence only: nothing here writes the routing registry, routing state
or any routing decision.
"""
from __future__ import annotations

import argparse
import dataclasses
import datetime
import fcntl
import hashlib
import json
import math
import os
import platform
import re
import shlex
import shutil
import signal
import subprocess
import sys
import tempfile
import time
from contextlib import contextmanager
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Mapping, Optional, Sequence

from . import constants as C
from .home import cct_home_path, unmigrated_note

# ── closed vocabularies and paths ─────────────────────────────────────

CONFIG_FILENAME = "refresh.json"
STATE_FILENAME = "refresh-state.json"
LOCK_FILENAME = "refresh.lock"
SCHEMA_VERSION = 1

KIND_ROUTING_EVAL = "routing-eval"
KIND_BENCHMARK = "benchmark"
_JOB_KINDS = (KIND_ROUTING_EVAL, KIND_BENCHMARK)

CAP_COST_KEY = "cost_usd"
CAP_WALL_KEY = "wall_clock_sec"
_CAP_KEYS = frozenset({CAP_COST_KEY, CAP_WALL_KEY})

STATUS_OK = "ok"
STATUS_CAPPED = "capped"
STATUS_FAILED = "failed"
STATUS_IN_PROGRESS = "in_progress"

REASON_COST_CAP = "cost_cap"
REASON_WALL_CLOCK_CAP = "wall_clock_cap"
REASON_SPEND_UNAVAILABLE = "spend_unaccountable"
REASON_RUN_FAILED = "run_failed"
REASON_IN_PROGRESS = "in_progress"
REASON_INTERRUPTED = "interrupted"

PARTIAL_MARKER_FILENAME = C.PARTIAL_MARKER_FILENAME
PARTIAL_DIR_PREFIX = ".partial-"

#: Failure backoff: a failed or capped job is retried no sooner than
#: cadence + min(MAX, BASE * 2**(failures-1)).
FAILURE_BACKOFF_BASE_SEC = 300
FAILURE_BACKOFF_MAX_SEC = 24 * 3600

_ISO_FMT = "%Y-%m-%dT%H:%M:%SZ"
_STAMP_FMT = "%Y%m%dT%H%M%SZ"
_NAME_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9._-]*$")

_TOP_KEYS = frozenset({"schema_version", "jobs"})
_BASE_JOB_KEYS = frozenset({"name", "kind", "cadence_sec", "caps"})
_ROUTING_EVAL_JOB_KEYS = _BASE_JOB_KEYS | {"preset", "evidence_root"}
_BENCHMARK_JOB_KEYS = _BASE_JOB_KEYS | {
    "benchmark", "backend", "model", "tasks", "runs", "attempt_timeout_sec",
}


# ── errors ────────────────────────────────────────────────────────────


class RefreshError(RuntimeError):
    """A configuration or state condition, never a job outcome."""


class RefreshConfigError(RefreshError):
    """The refresh configuration or something it names is invalid."""


class RefreshStateError(RefreshError):
    """The refresh state file is unreadable or malformed."""


class RefreshBusyError(RefreshError):
    """Another `cct refresh` holds the single-flight lock."""


class BudgetExceeded(Exception):
    """A job stopped at a cap (or because its spend was unaccountable)."""

    def __init__(self, reason: str, message: str = "") -> None:
        super().__init__(message or reason)
        self.reason = reason


class _Terminated(BaseException):
    """SIGTERM turned into an exception so a scheduler stop unwinds the
    same path as Ctrl-C: child process groups are killed, the lock is
    released, and the in_progress state record is left for the next
    invocation to normalize as an interrupted failure."""


def _sigterm_handler(signum: int, _frame: Any) -> None:
    raise _Terminated()


# ── configuration model and validation ────────────────────────────────


@dataclass(frozen=True)
class Caps:
    cost_usd: float
    wall_clock_sec: float

    def as_dict(self) -> dict[str, float]:
        return {CAP_COST_KEY: self.cost_usd, CAP_WALL_KEY: self.wall_clock_sec}


@dataclass(frozen=True)
class RoutingEvalJobSpec:
    preset: str
    evidence_root: str


@dataclass(frozen=True)
class BenchmarkJobSpec:
    benchmark: str
    backend: str
    model: str
    tasks: tuple[str, ...]
    runs: int = 1
    attempt_timeout_sec: Optional[int] = None


@dataclass(frozen=True)
class RefreshJob:
    name: str
    kind: str
    cadence_sec: float
    caps: Caps
    routing_eval: Optional[RoutingEvalJobSpec] = None
    benchmark: Optional[BenchmarkJobSpec] = None


@dataclass(frozen=True)
class RefreshConfig:
    schema_version: int
    jobs: tuple[RefreshJob, ...]
    path: Path

    def job(self, name: str) -> Optional[RefreshJob]:
        for job in self.jobs:
            if job.name == name:
                return job
        return None


def _is_finite_number(value: Any) -> bool:
    return (
        isinstance(value, (int, float))
        and not isinstance(value, bool)
        and math.isfinite(float(value))
    )


def _is_positive_number(value: Any) -> bool:
    return _is_finite_number(value) and float(value) > 0


def _require_positive_number(raw: Mapping[str, Any], key: str, where: str) -> float:
    if key not in raw:
        raise RefreshConfigError(f"{where}.{key} is required")
    value = raw[key]
    if not _is_positive_number(value):
        raise RefreshConfigError(
            f"{where}.{key} must be a number greater than 0 (got {value!r})"
        )
    return float(value)


def _require_str(raw: Mapping[str, Any], key: str, where: str, *, non_empty: bool = True) -> str:
    if key not in raw:
        raise RefreshConfigError(f"{where}.{key} is required")
    value = raw[key]
    if not isinstance(value, str):
        raise RefreshConfigError(f"{where}.{key} must be a string (got {type(value).__name__})")
    if non_empty and not value:
        raise RefreshConfigError(f"{where}.{key} must be a non-empty string")
    return value


def _check_closed(raw: Mapping[str, Any], allowed: frozenset, where: str) -> None:
    unknown = sorted(set(raw) - allowed)
    if unknown:
        raise RefreshConfigError(
            f"{where}: unknown key(s) {unknown} — the object is closed"
        )


def _parse_caps(raw: Any, where: str) -> Caps:
    if not isinstance(raw, Mapping):
        raise RefreshConfigError(f"{where}.caps must be an object")
    _check_closed(raw, _CAP_KEYS, f"{where}.caps")
    missing = sorted(_CAP_KEYS - set(raw))
    if missing:
        raise RefreshConfigError(
            f"{where}.caps requires {missing} explicitly (no defaults — "
            f"the automation.json cap shape)"
        )
    return Caps(
        cost_usd=_require_positive_number(raw, CAP_COST_KEY, f"{where}.caps"),
        wall_clock_sec=_require_positive_number(raw, CAP_WALL_KEY, f"{where}.caps"),
    )


def _parse_job(raw: Any, index: int, source: Path) -> RefreshJob:
    where = f"jobs[{index}]"
    if not isinstance(raw, Mapping):
        raise RefreshConfigError(f"{where} must be an object")
    kind = raw.get("kind")
    if kind not in _JOB_KINDS:
        raise RefreshConfigError(
            f"{where}.kind must be one of {list(_JOB_KINDS)} (got {kind!r})"
        )
    allowed = (
        _ROUTING_EVAL_JOB_KEYS if kind == KIND_ROUTING_EVAL
        else _BENCHMARK_JOB_KEYS
    )
    _check_closed(raw, allowed, where)
    name = _require_str(raw, "name", where)
    if not _NAME_RE.match(name):
        raise RefreshConfigError(
            f"{where}.name {name!r} must be path-safe ([A-Za-z0-9][A-Za-z0-9._-]*)"
        )
    cadence = _require_positive_number(raw, "cadence_sec", where)
    caps = _parse_caps(raw.get("caps"), where)
    if kind == KIND_ROUTING_EVAL:
        preset = _require_str(raw, "preset", where)
        evidence_root = _require_str(raw, "evidence_root", where)
        return RefreshJob(
            name=name, kind=kind, cadence_sec=cadence, caps=caps,
            routing_eval=RoutingEvalJobSpec(
                preset=preset, evidence_root=evidence_root,
            ),
        )
    model = _require_str(raw, "model", where, non_empty=False)
    benchmark = _require_str(raw, "benchmark", where)
    backend = _require_str(raw, "backend", where)
    tasks_raw = raw.get("tasks")
    if not isinstance(tasks_raw, list) or not tasks_raw or not all(
        isinstance(t, str) and t for t in tasks_raw
    ):
        raise RefreshConfigError(
            f"{where}.tasks must be a non-empty list of non-empty strings"
        )
    if len(set(tasks_raw)) != len(tasks_raw):
        raise RefreshConfigError(f"{where}.tasks contains a duplicate task id")
    runs = raw.get("runs", 1)
    if isinstance(runs, bool) or not isinstance(runs, int) or runs < 1:
        raise RefreshConfigError(f"{where}.runs must be a positive integer (got {runs!r})")
    timeout = raw.get("attempt_timeout_sec")
    if timeout is not None and (
        isinstance(timeout, bool) or not isinstance(timeout, int) or timeout <= 0
    ):
        raise RefreshConfigError(
            f"{where}.attempt_timeout_sec must be a positive integer (got {timeout!r})"
        )
    return RefreshJob(
        name=name, kind=kind, cadence_sec=cadence, caps=caps,
        benchmark=BenchmarkJobSpec(
            benchmark=benchmark, backend=backend, model=model,
            tasks=tuple(tasks_raw), runs=runs, attempt_timeout_sec=timeout,
        ),
    )


def parse_refresh_config(data: Any, *, source: Path) -> RefreshConfig:
    """Validate one parsed config document. Closed at every level."""
    if not isinstance(data, Mapping):
        raise RefreshConfigError("config root must be a JSON object")
    _check_closed(data, _TOP_KEYS, "config")
    if data.get("schema_version") != SCHEMA_VERSION or isinstance(
        data.get("schema_version"), bool
    ):
        raise RefreshConfigError(
            f"schema_version must be {SCHEMA_VERSION} (got {data.get('schema_version')!r})"
        )
    if "jobs" not in data:
        raise RefreshConfigError("jobs is required (use [] for no jobs)")
    raw_jobs = data["jobs"]
    if not isinstance(raw_jobs, list):
        raise RefreshConfigError("jobs must be a list")
    jobs = tuple(_parse_job(raw, i, source) for i, raw in enumerate(raw_jobs))
    seen: set[str] = set()
    for job in jobs:
        if job.name in seen:
            raise RefreshConfigError(f"duplicate job name {job.name!r}")
        seen.add(job.name)
    return RefreshConfig(
        schema_version=SCHEMA_VERSION, jobs=jobs, path=Path(source),
    )


def _refuse_unmigrated_home_entries(*paths: Path) -> None:
    """#594: a refresh entry still in the legacy home stops the command
    (naming `cct home migrate`) instead of letting a new state or lock
    file shadow it."""
    for path in paths:
        note = unmigrated_note(path)
        if note:
            raise RefreshConfigError(note)


def default_config_path() -> Path:
    return cct_home_path(CONFIG_FILENAME)


def default_state_path() -> Path:
    return cct_home_path(STATE_FILENAME)


def default_lock_path() -> Path:
    return cct_home_path(LOCK_FILENAME)


def load_refresh_config(path: Optional[Path] = None) -> RefreshConfig:
    """Load the refresh config. An absent file is the off-by-default
    state (no jobs). A legacy-home entry refuses with the migrate note."""
    path = Path(path) if path is not None else default_config_path()
    note = unmigrated_note(path)
    if note:
        raise RefreshConfigError(note)
    if not path.is_file():
        return RefreshConfig(schema_version=SCHEMA_VERSION, jobs=(), path=path)
    try:
        text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RefreshConfigError(f"{path}: cannot read: {exc}") from None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as exc:
        raise RefreshConfigError(
            f"{path}: not valid JSON (line {exc.lineno}, column {exc.colno}): {exc.msg}"
        ) from None
    try:
        return parse_refresh_config(data, source=path)
    except RefreshConfigError as exc:
        raise RefreshConfigError(f"{path}: {exc}") from None


# ── validated, resolved jobs ──────────────────────────────────────────


@dataclass(frozen=True)
class ValidatedRoutingEval:
    preset_path: Path
    scenario: Any
    registry_path: Path
    evidence_root: Path
    preferred_profile: str
    tier2_profiles: frozenset
    reconciler_id: str
    task_set_revision: str
    toolchain_digest: str
    profiles: Mapping[str, Mapping[str, Any]]
    harness_version: Optional[str]
    harness_sha: Optional[str]


@dataclass(frozen=True)
class ValidatedBenchmark:
    runs_root: Path
    dsn: str


def _resolve_preset(value: str, source: Path, repo_root: Path) -> Path:
    if "/" not in value and not value.endswith(".json") and not value.startswith("~"):
        return repo_root / "benchmarks" / "presets" / f"{value}.json"
    path = Path(value).expanduser()
    if not path.is_absolute():
        path = source.parent / path
    return path


def _resolved(path: "str | Path") -> Path:
    return Path(os.path.expanduser(str(path))).resolve()


def _validate_routing_eval(
    job: RefreshJob, analytics_cfg: Any, repo_root: Path, source: Path
) -> ValidatedRoutingEval:
    from benchmark_runner import _register
    from benchmark_runner.registry import get_adapter
    from benchmark_runner.routing_eval.evidence_set import EvidenceSetError
    from benchmark_runner.routing_eval.refresh_runner import (
        arc_feasibility_errors,
        derive_evaluation_params,
        derive_task_set_revision,
        harness_identity,
        toolchain_digest_of,
    )
    from benchmark_runner.routing_eval.routing_quality import ControlSetIncomplete
    from benchmark_runner.routing_eval.scenario_config import (
        ScenarioConfigError,
        load_scenario_config,
        resolve_registry_path,
    )
    from .routing_calibration import CalibrationError, assert_write_isolation, policy_from_config

    spec = job.routing_eval
    assert spec is not None
    where = f"job {job.name!r}"
    preset_path = _resolve_preset(spec.preset, source, repo_root)
    if not preset_path.is_file():
        raise RefreshConfigError(
            f"{where}: preset {spec.preset!r} not found at {preset_path}"
        )
    try:
        scenario = load_scenario_config(preset_path)
    except (ScenarioConfigError, OSError) as exc:
        raise RefreshConfigError(f"{where}: preset {spec.preset!r}: {exc}") from None
    if not scenario.task_filter:
        raise RefreshConfigError(
            f"{where}: preset {spec.preset!r} declares no task list — "
            f"a routing evaluation needs its tasks"
        )
    # benchmark adapter + every declared task must exist
    _register.register_all()
    try:
        adapter = get_adapter(scenario.benchmark)
    except Exception as exc:  # noqa: BLE001 — named registry refusal
        raise RefreshConfigError(
            f"{where}: preset benchmark {scenario.benchmark!r}: {exc}"
        ) from None
    known_tasks = {t.task_id for t in adapter.list_tasks()}
    missing_tasks = [t for t in scenario.task_filter if t not in known_tasks]
    if missing_tasks:
        raise RefreshConfigError(
            f"{where}: preset task(s) {missing_tasks} are not exposed by "
            f"benchmark {scenario.benchmark!r}"
        )
    arm_registry = next(
        (a.registry for a in scenario.arms if a.kind == "cct_router"), None
    )
    try:
        registry_path = resolve_registry_path(arm_registry, scenario.source_dir)
    except ScenarioConfigError as exc:
        raise RefreshConfigError(f"{where}: registry: {exc}") from None
    if not registry_path.is_file():
        raise RefreshConfigError(
            f"{where}: routing registry not found at {registry_path}"
        )
    try:
        params = derive_evaluation_params(registry_path)
    except (ControlSetIncomplete, EvidenceSetError, ValueError) as exc:
        raise RefreshConfigError(f"{where}: routing registry: {exc}") from None
    arc_errors = arc_feasibility_errors(scenario, params)
    if arc_errors:
        raise RefreshConfigError(
            f"{where}: preset/registry cannot prove the routing arc before "
            f"spending anything: " + "; ".join(arc_errors)
        )

    evidence_root = _resolved(spec.evidence_root)
    configured_roots = tuple(
        getattr(analytics_cfg, "routing_evidence_roots", ()) or ()
    )
    if not configured_roots:
        raise RefreshConfigError(
            f"{where}: routing_evidence_roots is not configured — "
            f"evidence_root {spec.evidence_root!r} is not a root the "
            f"Calibration panel reads"
        )
    if not any(_resolved(r) == evidence_root for r in configured_roots):
        raise RefreshConfigError(
            f"{where}: evidence_root {spec.evidence_root!r} is not one of the "
            f"configured routing_evidence_roots — a set published there "
            f"would never be read"
        )

    block = getattr(analytics_cfg, "routing_calibration", None) or {}
    root = block.get("root")
    if not root:
        raise RefreshConfigError(
            f"{where}: routing_calibration.root is not configured — the "
            f"held-out evaluation has nowhere to persist its report"
        )
    try:
        policy_from_config(analytics_cfg)
        assert_write_isolation(root, configured_roots)
    except CalibrationError as exc:
        raise RefreshConfigError(f"{where}: calibration config: {exc}") from None

    identity = harness_identity(repo_root)
    revision = derive_task_set_revision(scenario.benchmark, scenario.task_filter, adapter)
    digest = toolchain_digest_of(identity)
    return ValidatedRoutingEval(
        preset_path=preset_path,
        scenario=scenario,
        registry_path=registry_path,
        evidence_root=evidence_root,
        preferred_profile=params["preferred_profile"],
        tier2_profiles=frozenset(params["tier2_profiles"]),
        reconciler_id=params["reconciler_id"],
        task_set_revision=revision,
        toolchain_digest=digest,
        profiles=params["profiles"],
        harness_version=identity.get("harness_version"),
        harness_sha=identity.get("harness_sha"),
    )


def _validate_benchmark(
    job: RefreshJob, analytics_cfg: Any, repo_root: Path
) -> ValidatedBenchmark:
    from benchmark_runner import _register
    from benchmark_runner.registry import get_adapter, get_backend

    spec = job.benchmark
    assert spec is not None
    where = f"job {job.name!r}"
    _register.register_all()
    try:
        adapter = get_adapter(spec.benchmark)
    except Exception as exc:  # noqa: BLE001 — named registry refusal
        raise RefreshConfigError(
            f"{where}: benchmark {spec.benchmark!r}: {exc}"
        ) from None
    try:
        get_backend(spec.backend, spec.model)
    except Exception as exc:  # noqa: BLE001 — named registry refusal
        raise RefreshConfigError(
            f"{where}: backend {spec.backend!r}: {exc}"
        ) from None
    known_tasks = {t.task_id for t in adapter.list_tasks()}
    missing = [t for t in spec.tasks if t not in known_tasks]
    if missing:
        raise RefreshConfigError(
            f"{where}: task(s) {missing} are not exposed by benchmark "
            f"{spec.benchmark!r}"
        )
    raw_root = getattr(analytics_cfg, "benchmark_runs_root", "") or ""
    if not raw_root:
        raise RefreshConfigError(
            f"{where}: benchmark_runs_root is not configured — the run "
            f"would have nowhere to land"
        )
    runs_root = _resolved(raw_root)
    if not runs_root.is_dir():
        raise RefreshConfigError(
            f"{where}: benchmark_runs_root is not a directory: {raw_root}"
        )
    dsn = getattr(analytics_cfg, "dsn", "") or ""
    if not dsn:
        raise RefreshConfigError(
            f"{where}: no store is configured (dsn) — the refresh could not "
            f"ingest the run into the Benchmark tab"
        )
    return ValidatedBenchmark(runs_root=runs_root, dsn=dsn)


def validate_config(
    config: RefreshConfig, analytics_cfg: Any, *, repo_root: Path
) -> dict[str, Any]:
    """Resolve and validate every job before the first one runs.

    Returns a name -> ValidatedRoutingEval | ValidatedBenchmark mapping.
    One broken job refuses the whole invocation (FR-1)."""
    out: dict[str, Any] = {}
    for job in config.jobs:
        if job.kind == KIND_ROUTING_EVAL:
            out[job.name] = _validate_routing_eval(
                job, analytics_cfg, repo_root, config.path
            )
        else:
            out[job.name] = _validate_benchmark(job, analytics_cfg, repo_root)
    return out


# ── state, cadence, estimates ─────────────────────────────────────────


def now_epoch() -> float:
    return time.time()


def iso_from_epoch(epoch: float) -> str:
    return datetime.datetime.fromtimestamp(
        float(epoch), tz=datetime.timezone.utc
    ).strftime(_ISO_FMT)


def parse_iso(value: Any) -> Optional[float]:
    if not isinstance(value, str) or not value:
        return None
    try:
        dt = datetime.datetime.strptime(value, _ISO_FMT)
    except ValueError:
        return None
    return dt.replace(tzinfo=datetime.timezone.utc).timestamp()


def empty_state() -> dict[str, Any]:
    return {"schema_version": SCHEMA_VERSION, "jobs": {}}


def load_state(path: Path) -> dict[str, Any]:
    path = Path(path)
    if not path.is_file():
        return empty_state()
    try:
        text = path.read_text(encoding="utf-8")
        data = json.loads(text)
    except OSError as exc:
        raise RefreshStateError(f"{path}: cannot read refresh state: {exc}") from None
    except json.JSONDecodeError as exc:
        raise RefreshStateError(
            f"{path}: refresh state is not valid JSON (line {exc.lineno}): {exc.msg}"
        ) from None
    if not isinstance(data, dict) or data.get("schema_version") != SCHEMA_VERSION:
        raise RefreshStateError(
            f"{path}: refresh state must be an object with schema_version {SCHEMA_VERSION}"
        )
    jobs = data.get("jobs")
    if not isinstance(jobs, dict):
        raise RefreshStateError(f"{path}: refresh state 'jobs' must be an object")
    return data


def save_state(path: Path, state: Mapping[str, Any]) -> None:
    path = Path(path)
    payload = json.dumps(state, sort_keys=True, indent=2) + "\n"
    tmp = None
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fd, tmp = tempfile.mkstemp(prefix=".refresh-state.", dir=str(path.parent))
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(payload)
        os.replace(tmp, path)
    except OSError as exc:
        if tmp is not None:
            try:
                os.unlink(tmp)
            except OSError:
                pass
        raise RefreshStateError(
            f"could not write refresh state {path}: {exc}"
        ) from None


def failure_backoff_sec(consecutive_failures: int) -> float:
    n = max(1, int(consecutive_failures))
    return float(min(FAILURE_BACKOFF_MAX_SEC, FAILURE_BACKOFF_BASE_SEC * (2 ** (n - 1))))


def record_for(state: Mapping[str, Any], name: str) -> Optional[Mapping[str, Any]]:
    jobs = state.get("jobs") or {}
    rec = jobs.get(name)
    return rec if isinstance(rec, Mapping) else None


def _scrub_reason(text: str, secret_values: Sequence[str] = ()) -> str:
    """Strip credential values, secret patterns and the home prefix from an
    exception message before it is stored in state or printed."""
    from benchmark_runner.routing_eval.redaction import scrub_text

    return scrub_text(text, secret_values=secret_values)


def _int_or_zero(value: Any) -> int:
    return value if isinstance(value, int) and not isinstance(value, bool) else 0


def _interrupted_record(
    job: RefreshJob, record: Mapping[str, Any]
) -> dict[str, Any]:
    """A leftover ``in_progress`` record is a job that was interrupted or
    crashed before it could record its outcome: treat it as a failure with
    the normal backoff, so killing the command every tick cannot spend on
    every tick."""
    attempt = parse_iso(record.get("last_attempt_at"))
    if attempt is None:
        attempt = 0.0
    failures = _int_or_zero(record.get("consecutive_failures")) + 1
    return {
        **dict(record),
        "last_status": STATUS_FAILED,
        "last_reason": REASON_INTERRUPTED,
        "consecutive_failures": failures,
        "next_due_at": iso_from_epoch(
            next_due_after(job, attempt, STATUS_FAILED, failures)
        ),
        "last_outcome": {"kind": "failed", "reason": REASON_INTERRUPTED},
    }


def job_is_due(job: RefreshJob, record: Optional[Mapping[str, Any]], now: float) -> bool:
    if not record:
        return True
    if record.get("last_status") == STATUS_IN_PROGRESS:
        record = _interrupted_record(job, record)
    next_due = parse_iso(record.get("next_due_at"))
    if next_due is None:
        last = parse_iso(record.get("last_attempt_at"))
        if last is None:
            return True
        next_due = last + job.cadence_sec
    return now >= next_due


def next_due_after(
    job: RefreshJob, attempt_at: float, status: str, consecutive_failures: int
) -> float:
    if status == STATUS_OK:
        return attempt_at + job.cadence_sec
    return attempt_at + job.cadence_sec + failure_backoff_sec(consecutive_failures)


@dataclass(frozen=True)
class JobPlan:
    job: RefreshJob
    due: bool
    next_due_at: Optional[str]
    estimate_usd: Optional[float]
    estimate_elapsed_sec: Optional[float]
    estimate_provenance: Optional[str]


def plan_jobs(
    config: RefreshConfig, state: Mapping[str, Any], now: float
) -> list[JobPlan]:
    plans: list[JobPlan] = []
    for job in config.jobs:
        record = record_for(state, job.name)
        if record and record.get("last_status") == STATUS_IN_PROGRESS:
            record = _interrupted_record(job, record)
        due = job_is_due(job, record, now)
        next_due = None
        if not due and record:
            next_due = record.get("next_due_at")
            if not isinstance(next_due, str):
                nd = parse_iso(record.get("last_attempt_at"))
                if nd is not None:
                    next_due = iso_from_epoch(nd + job.cadence_sec)
        est_usd = est_elapsed = est_prov = None
        if record:
            if _is_finite_number(record.get("last_spend_usd")):
                est_usd = float(record["last_spend_usd"])
                est_prov = record.get("last_spend_provenance")
            if _is_finite_number(record.get("last_elapsed_sec")):
                est_elapsed = float(record["last_elapsed_sec"])
        plans.append(JobPlan(
            job=job, due=due, next_due_at=next_due,
            estimate_usd=est_usd, estimate_elapsed_sec=est_elapsed,
            estimate_provenance=est_prov,
        ))
    return plans


# ── single-flight lock ────────────────────────────────────────────────


@contextmanager
def refresh_lock(path: Path):
    path = Path(path)
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        fh = open(path, "a+", encoding="utf-8")
    except OSError as exc:
        raise RefreshError(f"cannot open the refresh lock {path}: {exc}") from None
    try:
        fcntl.flock(fh.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        fh.close()
        raise RefreshBusyError(
            f"another cct refresh holds the lock ({path}) — refusing (a "
            f"scheduled refresh never queues)"
        ) from None
    try:
        yield
    finally:
        try:
            fcntl.flock(fh.fileno(), fcntl.LOCK_UN)
        finally:
            fh.close()


# ── budget accounting ─────────────────────────────────────────────────


@dataclass
class JobBudget:
    """Per-job cap accounting. ``clock`` defaults to the monotonic clock
    so wall time is unaffected by system clock changes; tests inject one."""

    caps: Caps
    started_monotonic: float
    clock: Callable[[], float]
    spent_usd: float = 0.0
    _provenances: list[str] = field(default_factory=list)
    completed_records: list[Any] = field(default_factory=list)
    completed_cells: list[Any] = field(default_factory=list)

    @classmethod
    def start(
        cls, caps: Caps, clock: Callable[[], float] = time.monotonic
    ) -> "JobBudget":
        return cls(caps=caps, started_monotonic=clock(), clock=clock)

    @property
    def elapsed_sec(self) -> float:
        return max(0.0, self.clock() - self.started_monotonic)

    def remaining_wall_sec(self) -> float:
        return max(0.0, self.caps.wall_clock_sec - self.elapsed_sec)

    @property
    def spend_provenance(self) -> Optional[str]:
        kinds = sorted(set(self._provenances))
        if not kinds:
            return None
        return kinds[0] if len(kinds) == 1 else "mixed"

    def check(self) -> None:
        if self.elapsed_sec >= self.caps.wall_clock_sec:
            raise BudgetExceeded(
                REASON_WALL_CLOCK_CAP,
                f"wall-clock cap {self.caps.wall_clock_sec}s reached "
                f"({self.elapsed_sec:.1f}s elapsed)",
            )
        if self.spent_usd >= self.caps.cost_usd:
            raise BudgetExceeded(
                REASON_COST_CAP,
                f"cost cap ${self.caps.cost_usd:.2f} reached "
                f"(${self.spent_usd:.2f} spent)",
            )

    def child_wall_seconds(self) -> int:
        return max(1, int(math.floor(self.remaining_wall_sec())))

    def charge(self, value: Any, provenance: Any) -> None:
        """Charge one invocation's resolved cost. Unavailable spend stops
        the job immediately — a zero debit would silently bypass the cap."""
        if (
            provenance not in ("measured", "estimated")
            or not _is_finite_number(value)
            or float(value) < 0
        ):
            raise BudgetExceeded(
                REASON_SPEND_UNAVAILABLE,
                "invocation spend is unavailable — the cost cap cannot be "
                "enforced; refusing to continue uncapped",
            )
        self.spent_usd += float(value)
        self._provenances.append(str(provenance))

    def record_routing_run(self, record: Mapping[str, Any]) -> None:
        self.completed_records.append(record)
        cost = record.get("cost") if isinstance(record, Mapping) else None
        cost = cost if isinstance(cost, Mapping) else {}
        self.charge(cost.get("value"), cost.get("provenance"))

    def record_cell(self, cell: Any) -> None:
        self.completed_cells.append(cell)
        self.charge(
            getattr(cell, "cost_value", None),
            getattr(cell, "cost_provenance", "unavailable"),
        )


# ── partial results ───────────────────────────────────────────────────


def _cell_doc(cell: Any) -> Any:
    if dataclasses.is_dataclass(cell):
        return dataclasses.asdict(cell)
    return cell


def _partial_doc(
    *,
    job: RefreshJob,
    reason: str,
    budget: JobBudget,
    provenance: Mapping[str, Any],
    evidence_set_id: Optional[str] = None,
    run_dir: Optional[Path] = None,
) -> dict[str, Any]:
    return {
        "schema_version": 1,
        "partial": True,
        "kind": job.kind,
        "job": job.name,
        "reason": reason,
        "caps": job.caps.as_dict(),
        "spend_usd": budget.spent_usd,
        "spend_provenance": budget.spend_provenance,
        "elapsed_sec": budget.elapsed_sec,
        "provenance": dict(provenance),
        **({"evidence_set_id": evidence_set_id} if evidence_set_id else {}),
        **({"run_dir": str(run_dir)} if run_dir is not None else {}),
    }


def write_routing_partial(
    evidence_root: Path,
    *,
    job: RefreshJob,
    reason: str,
    budget: JobBudget,
    provenance: Mapping[str, Any],
    now: float,
    secret_values: Sequence[str] = (),
) -> Path:
    """Write a hidden partial entry under the evidence root.

    Dot-prefixed entries are invisible to ``discover_evidence_sets``, so
    no loader, gate or Studio payload can ever see it; it is never renamed
    into a set and carries no verdict."""
    evidence_root = Path(evidence_root)
    evidence_root.mkdir(parents=True, exist_ok=True)
    stamp = datetime.datetime.fromtimestamp(
        float(now), tz=datetime.timezone.utc
    ).strftime(_STAMP_FMT)
    base = f"{PARTIAL_DIR_PREFIX}{job.name}-{stamp}"
    target = evidence_root / base
    suffix = 1
    while target.exists():
        target = evidence_root / f"{base}-{suffix}"
        suffix += 1
    target.mkdir(parents=True)
    doc = _partial_doc(
        job=job, reason=reason, budget=budget, provenance=provenance,
    )
    doc["records"] = list(budget.completed_records)
    doc["cells"] = [_cell_doc(c) for c in budget.completed_cells]
    from benchmark_runner.routing_eval.redaction import scrub

    doc = scrub(doc, secret_values=secret_values)
    (target / PARTIAL_MARKER_FILENAME).write_text(
        json.dumps(doc, sort_keys=True, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    return target


def write_benchmark_partial(
    run_dir: Path,
    *,
    job: RefreshJob,
    reason: str,
    budget: JobBudget,
    provenance: Mapping[str, Any],
) -> Path:
    """Mark a benchmark run directory partial at its root. Correlate skips
    any run record under a partial-marked tree, so it is never ingested."""
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    doc = _partial_doc(
        job=job, reason=reason, budget=budget, provenance=provenance,
        run_dir=run_dir,
    )
    marker = run_dir / PARTIAL_MARKER_FILENAME
    marker.write_text(
        json.dumps(doc, sort_keys=True, indent=2, default=str) + "\n",
        encoding="utf-8",
    )
    return marker


# ── benchmark attempt guard ───────────────────────────────────────────


def _price_table_from_analytics(analytics_cfg: Any) -> Optional[Mapping[str, Any]]:
    pricing = getattr(analytics_cfg, "pricing", None)
    models = getattr(pricing, "models", None) or {}
    if not isinstance(models, Mapping) or not models:
        return None
    table: dict[str, dict[str, float]] = {}
    for model_id, rate in models.items():
        table[str(model_id)] = {
            "input": float(rate.input),
            "output": float(rate.output),
            "cache_read": float(rate.cache_read),
            "cache_write": float(rate.cache_write),
        }
    canonical = json.dumps(table, sort_keys=True, separators=(",", ":"))
    version = "sa-pricing:" + hashlib.sha256(canonical.encode("utf-8")).hexdigest()[:16]
    return {"version": version, "models": table}


def _attempt_transcript_text(attempt_dir: Path) -> Optional[str]:
    for name in ("transcript.json", "transcript.jsonl", "transcript.txt"):
        path = attempt_dir / name
        if path.is_file():
            try:
                return path.read_text(encoding="utf-8", errors="replace")
            except OSError:
                return None
    return None


def resolve_attempt_cost(
    attempt_dir: Path, model: str, analytics_cfg: Any
) -> tuple[Optional[float], str]:
    """Resolve one benchmark attempt's spend: measured transcript
    ``total_cost_usd``, else tokens x the operator price table, else
    unavailable. Never a zero default."""
    from benchmark_runner.routing_eval.cost_reader import (
        estimate_cost,
        measured_cost,
    )

    attempt_dir = Path(attempt_dir)
    model_id = model
    record_path = attempt_dir / "run-record.json"
    try:
        record = json.loads(record_path.read_text(encoding="utf-8"))
        inv = (record.get("backend_invocation") or {})
        if isinstance(inv, Mapping) and isinstance(inv.get("model"), str) and inv["model"]:
            model_id = inv["model"]
    except (OSError, json.JSONDecodeError, TypeError):
        pass

    text = _attempt_transcript_text(attempt_dir)
    if text is not None:
        value = measured_cost(text)
        if value is not None:
            return float(value), "measured"

    try:
        stats = json.loads((attempt_dir / "stats.json").read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError):
        return None, "unavailable"
    tokens = {
        "input": stats.get("tokens_input"),
        "output": stats.get("tokens_output"),
        "cache_read": stats.get("cache_read_tokens"),
        "cache_write": stats.get("cache_write_tokens"),
    }
    table = _price_table_from_analytics(analytics_cfg)
    if table is None:
        return None, "unavailable"
    cost = estimate_cost(tokens, model_id or None, table)
    if cost.provenance == "estimated" and cost.value is not None:
        return float(cost.value), "estimated"
    return None, "unavailable"


class BenchmarkAttemptGuard:
    """The attempt guard handed to ``run_benchmark``: checks the budget
    before each attempt, bounds the attempt timeout by the remaining wall
    time, and charges each attempt's resolved spend after it is written."""

    def __init__(
        self,
        budget: JobBudget,
        model: str,
        analytics_cfg: Any,
        *,
        job: "RefreshJob | None" = None,
        provenance_fn: "Callable[[Path], Mapping[str, Any]] | None" = None,
    ) -> None:
        self.budget = budget
        self.model = model
        self.analytics_cfg = analytics_cfg
        self.job = job
        self._provenance_fn = provenance_fn
        self.run_dir: Optional[Path] = None

    def run_started(self, run_dir: Path) -> None:
        self.run_dir = Path(run_dir)
        if self.job is not None:
            # mark the run in progress at once: a crash or a correlate that
            # runs while this job is in flight must never ingest it
            provenance = (
                self._provenance_fn(self.run_dir)
                if self._provenance_fn is not None else {}
            )
            write_benchmark_partial(
                self.run_dir, job=self.job, reason=REASON_IN_PROGRESS,
                budget=self.budget, provenance=provenance,
            )

    def before_attempt(self) -> None:
        self.budget.check()

    def remaining_wall_seconds(self) -> float:
        return self.budget.remaining_wall_sec()

    def after_attempt(self, attempt_dir: Path) -> None:
        value, provenance = resolve_attempt_cost(
            attempt_dir, self.model, self.analytics_cfg
        )
        self.budget.charge(value, provenance)


# ── job execution ─────────────────────────────────────────────────────


@dataclass
class JobOutcome:
    name: str
    kind: str
    status: str
    reason: Optional[str] = None
    spend_usd: float = 0.0
    spend_provenance: Optional[str] = None
    elapsed_sec: float = 0.0
    evidence_set_id: Optional[str] = None
    evidence_existed: Optional[bool] = None
    evaluation_ok: Optional[bool] = None
    evaluation_error: Optional[str] = None
    run_dir: Optional[str] = None
    partial_path: Optional[str] = None
    partial_reason: Optional[str] = None
    provenance: Mapping[str, Any] = field(default_factory=dict)


class RefreshExecutor:
    """Runs the due jobs, owns state updates. Tests subclass it to
    substitute the routing/benchmark/calibration/store boundaries."""

    def __init__(
        self,
        config: RefreshConfig,
        analytics_cfg: Any,
        validated: Mapping[str, Any],
        state: dict[str, Any],
        *,
        repo_root: Path,
        state_path: Path,
        now: Callable[[], float] = now_epoch,
        monotonic: Callable[[], float] = time.monotonic,
    ) -> None:
        self.config = config
        self.analytics_cfg = analytics_cfg
        self.validated = validated
        self.state = state
        self.repo_root = Path(repo_root)
        self.state_path = Path(state_path)
        self._now = now
        self._monotonic = monotonic

    # ── real boundaries (overridden by tests) ─────────────────────────

    def _run_benchmark(
        self,
        benchmark: str,
        backend: str,
        model: str,
        *,
        runs: int,
        runs_root: Path,
        task_filter: list[str],
        attempt_timeout_seconds: Optional[int],
        attempt_guard: Any,
    ) -> Path:
        from benchmark_runner.run import run_benchmark

        return run_benchmark(
            benchmark, backend, model,
            runs=runs, runs_root=runs_root, task_filter=task_filter,
            attempt_timeout_seconds=attempt_timeout_seconds,
            attempt_guard=attempt_guard,
        )

    def _open_store(self, dsn: str) -> Any:
        from .relational.db import Database, apply_ddl

        db = Database.connect(dsn)
        apply_ddl(db)
        return db

    def _correlate(self, db: Any, runs_root: Path) -> Any:
        from . import correlate as cor

        return cor.run(db, runs_root)

    def _run_calibration(self, analytics_cfg: Any) -> Mapping[str, Any]:
        from .routing_calibration import run_evaluation

        return run_evaluation(analytics_cfg)

    def _publish_routing_set(
        self,
        job: RefreshJob,
        validated: ValidatedRoutingEval,
        budget: JobBudget,
        workdir: Path,
    ) -> Any:
        from benchmark_runner.routing_eval.refresh_runner import (
            live_harness_command,
            prepare_baseline_worktree,
            publish_routing_set,
        )

        baseline = prepare_baseline_worktree(workdir / "baseline")
        live_cmd = live_harness_command(self.repo_root, stdin=False)
        return publish_routing_set(
            scenario=validated.scenario,
            registry_path=validated.registry_path,
            output_root=validated.evidence_root,
            repo_root=self.repo_root,
            benchmark_id=validated.scenario.benchmark,
            preferred_profile=validated.preferred_profile,
            tier2_profiles=validated.tier2_profiles,
            reconciler_id=validated.reconciler_id,
            task_set_revision=validated.task_set_revision,
            toolchain_digest=validated.toolchain_digest,
            workdir=workdir / "work",
            baseline_worktree=baseline,
            ordinary_harness_cmd=live_cmd,
            sweep_harness_cmd=live_cmd,
            budget=budget,
            sleep_cmd="sleep",
        )

    # ── provenance ────────────────────────────────────────────────────

    def _routing_provenance(self, validated: ValidatedRoutingEval) -> dict[str, Any]:
        preferred = validated.profiles.get(validated.preferred_profile) or {}
        return {
            "harness_version": validated.harness_version,
            "harness_sha": validated.harness_sha,
            "backend": preferred.get("backend"),
            "provider": preferred.get("provider"),
            "model": preferred.get("model"),
            "profiles": {
                pid: {
                    "backend": d.get("backend"),
                    "provider": d.get("provider"),
                    "model": d.get("model"),
                }
                for pid, d in sorted(validated.profiles.items())
            },
        }

    def _benchmark_provenance(
        self, job: RefreshJob, validated: ValidatedBenchmark, run_dir: Optional[Path]
    ) -> dict[str, Any]:
        from benchmark_runner.routing_eval.refresh_runner import harness_identity

        identity = harness_identity(self.repo_root)
        spec = job.benchmark
        assert spec is not None
        provider = None
        if run_dir is not None:
            for record_path in sorted(Path(run_dir).rglob("run-record.json")):
                try:
                    record = json.loads(record_path.read_text(encoding="utf-8"))
                    meta = (record.get("backend") or {}).get("metadata") or {}
                    provider = (
                        meta.get("provider_id")
                        or meta.get("provider")
                        or meta.get("family")
                    )
                    if provider:
                        break
                except (OSError, json.JSONDecodeError, AttributeError):
                    continue
        return {
            "harness_version": identity.get("harness_version"),
            "harness_sha": identity.get("harness_sha"),
            "backend": spec.backend,
            "provider": provider,
            "model": spec.model,
        }

    # ── job runners ───────────────────────────────────────────────────

    def _run_routing_job(
        self, job: RefreshJob, validated: ValidatedRoutingEval, budget: JobBudget,
        workdir: Path,
    ) -> JobOutcome:
        provenance = self._routing_provenance(validated)
        outcome = JobOutcome(name=job.name, kind=job.kind, status=STATUS_OK,
                             provenance=provenance)
        try:
            published = self._publish_routing_set(job, validated, budget, workdir)
        except BudgetExceeded as exc:
            return self._capped_routing_outcome(
                job, validated, budget, provenance, exc, outcome
            )
        except Exception as exc:  # noqa: BLE001 — a job failure, never a crash
            if budget.elapsed_sec >= job.caps.wall_clock_sec:
                # the deadline expired inside the failure (e.g. a child
                # stopped by the remaining-wall bound): a cap, not a verdict
                return self._capped_routing_outcome(
                    job, validated, budget, provenance,
                    BudgetExceeded(REASON_WALL_CLOCK_CAP, str(exc)), outcome,
                )
            from benchmark_runner.routing_eval.redaction import (
                secret_values_from_registry,
            )

            secrets = secret_values_from_registry(validated.registry_path)
            partial_dir = write_routing_partial(
                validated.evidence_root,
                job=job, reason=REASON_RUN_FAILED, budget=budget,
                provenance=provenance, now=self._now(),
                secret_values=secrets,
            )
            outcome.status = STATUS_FAILED
            outcome.reason = _scrub_reason(
                f"{type(exc).__name__}: {exc}", secrets
            )
            outcome.spend_usd = budget.spent_usd
            outcome.spend_provenance = budget.spend_provenance
            outcome.elapsed_sec = budget.elapsed_sec
            outcome.partial_path = str(partial_dir)
            outcome.partial_reason = REASON_RUN_FAILED
            return outcome
        outcome.evidence_set_id = published.set_id
        outcome.evidence_existed = bool(published.existed)
        try:
            summary = self._run_calibration(self.analytics_cfg)
            outcome.evaluation_ok = True
            outcome.reason = None
        except Exception as exc:  # noqa: BLE001 — the set stays; the job reports it
            from benchmark_runner.routing_eval.redaction import (
                secret_values_from_registry,
            )

            outcome.evaluation_ok = False
            outcome.evaluation_error = _scrub_reason(
                f"{type(exc).__name__}: {exc}",
                secret_values_from_registry(validated.registry_path),
            )
            outcome.status = STATUS_FAILED
            outcome.reason = f"calibration evaluation failed: {outcome.evaluation_error}"
            outcome.spend_usd = budget.spent_usd
            outcome.spend_provenance = budget.spend_provenance
            outcome.elapsed_sec = budget.elapsed_sec
            return outcome
        outcome.spend_usd = budget.spent_usd
        outcome.spend_provenance = budget.spend_provenance
        outcome.elapsed_sec = budget.elapsed_sec
        # keep the evaluation summary small and JSON-safe
        outcome.provenance = {**provenance, "evaluation": dict(summary)}
        return outcome

    def _capped_routing_outcome(
        self,
        job: RefreshJob,
        validated: ValidatedRoutingEval,
        budget: JobBudget,
        provenance: Mapping[str, Any],
        exc: BudgetExceeded,
        outcome: JobOutcome,
    ) -> JobOutcome:
        from benchmark_runner.routing_eval.redaction import (
            secret_values_from_registry,
        )

        partial_dir = write_routing_partial(
            validated.evidence_root,
            job=job, reason=exc.reason, budget=budget,
            provenance=provenance, now=self._now(),
            secret_values=secret_values_from_registry(validated.registry_path),
        )
        outcome.status = STATUS_CAPPED
        outcome.reason = exc.reason
        outcome.spend_usd = budget.spent_usd
        outcome.spend_provenance = budget.spend_provenance
        outcome.elapsed_sec = budget.elapsed_sec
        outcome.partial_path = str(partial_dir)
        outcome.partial_reason = exc.reason
        outcome.provenance = provenance
        return outcome

    def _run_benchmark_job(
        self, job: RefreshJob, validated: ValidatedBenchmark, budget: JobBudget,
        workdir: Path,
    ) -> JobOutcome:
        spec = job.benchmark
        assert spec is not None
        outcome = JobOutcome(name=job.name, kind=job.kind, status=STATUS_OK)
        guard = BenchmarkAttemptGuard(
            budget, spec.model, self.analytics_cfg,
            job=job,
            provenance_fn=lambda rd: self._benchmark_provenance(
                job, validated, rd
            ),
        )
        try:
            run_dir = self._run_benchmark(
                spec.benchmark, spec.backend, spec.model,
                runs=spec.runs, runs_root=validated.runs_root,
                task_filter=list(spec.tasks),
                attempt_timeout_seconds=spec.attempt_timeout_sec,
                attempt_guard=guard,
            )
            # a run that reached its cap on the last attempt is capped, not ok
            budget.check()
            # only a completed run outside every cap loses the in-progress
            # partial marker; correlate may now ingest it
            marker = Path(run_dir) / PARTIAL_MARKER_FILENAME
            if marker.exists():
                marker.unlink()
        except BudgetExceeded as exc:
            run_dir = guard.run_dir
            provenance = self._benchmark_provenance(job, validated, run_dir)
            partial_marker = None
            if run_dir is not None:
                partial_marker = write_benchmark_partial(
                    run_dir, job=job, reason=exc.reason, budget=budget,
                    provenance=provenance,
                )
            outcome.status = STATUS_CAPPED
            outcome.reason = exc.reason
            outcome.spend_usd = budget.spent_usd
            outcome.spend_provenance = budget.spend_provenance
            outcome.elapsed_sec = budget.elapsed_sec
            outcome.run_dir = str(run_dir) if run_dir is not None else None
            outcome.partial_path = str(partial_marker) if partial_marker else None
            outcome.partial_reason = exc.reason
            outcome.provenance = provenance
            return outcome
        except Exception as exc:  # noqa: BLE001 — a job failure, never a crash
            run_dir = guard.run_dir
            provenance = self._benchmark_provenance(job, validated, run_dir)
            wall_hit = budget.elapsed_sec >= job.caps.wall_clock_sec
            # FR-5: a failed or capped run is marked partial and never
            # ingested — including a run that raised after creating its
            # directory (a later correlate skips partial-marked trees).
            partial_marker = None
            if run_dir is not None:
                reason = (REASON_WALL_CLOCK_CAP if wall_hit
                          else REASON_RUN_FAILED)
                partial_marker = write_benchmark_partial(
                    run_dir, job=job, reason=reason,
                    budget=budget, provenance=provenance,
                )
            if wall_hit and run_dir is not None:
                outcome.status = STATUS_CAPPED
                outcome.reason = REASON_WALL_CLOCK_CAP
                outcome.partial_reason = REASON_WALL_CLOCK_CAP
            else:
                outcome.status = STATUS_FAILED
                outcome.reason = _scrub_reason(f"{type(exc).__name__}: {exc}")
                outcome.partial_reason = (
                    REASON_RUN_FAILED if partial_marker is not None else None
                )
            outcome.spend_usd = budget.spent_usd
            outcome.spend_provenance = budget.spend_provenance
            outcome.elapsed_sec = budget.elapsed_sec
            outcome.run_dir = str(run_dir) if run_dir is not None else None
            outcome.partial_path = str(partial_marker) if partial_marker else None
            outcome.provenance = provenance
            return outcome
        outcome.run_dir = str(run_dir)
        provenance = self._benchmark_provenance(job, validated, run_dir)
        outcome.provenance = provenance
        try:
            db = self._open_store(validated.dsn)
            try:
                self._correlate(db, validated.runs_root)
            finally:
                close = getattr(db, "close", None)
                if callable(close):
                    close()
        except Exception as exc:  # noqa: BLE001
            outcome.status = STATUS_FAILED
            outcome.reason = _scrub_reason(
                f"correlate failed: {type(exc).__name__}: {exc}"
            )
        outcome.spend_usd = budget.spent_usd
        outcome.spend_provenance = budget.spend_provenance
        outcome.elapsed_sec = budget.elapsed_sec
        return outcome

    # ── top-level run ─────────────────────────────────────────────────

    def _mark_in_progress(self, job: RefreshJob, started: float) -> None:
        prev = record_for(self.state, job.name) or {}
        jobs = self.state.setdefault("jobs", {})
        jobs[job.name] = {
            **dict(prev),
            "last_attempt_at": iso_from_epoch(started),
            "last_status": STATUS_IN_PROGRESS,
            "last_reason": None,
        }
        save_state(self.state_path, self.state)

    def _reconcile_interrupted(self) -> None:
        jobs = self.state.setdefault("jobs", {})
        changed = False
        for job in self.config.jobs:
            rec = jobs.get(job.name)
            if isinstance(rec, Mapping) and rec.get("last_status") == STATUS_IN_PROGRESS:
                jobs[job.name] = _interrupted_record(job, rec)
                changed = True
        if changed:
            save_state(self.state_path, self.state)

    def run_job(self, job: RefreshJob, *, started_at: Optional[float] = None) -> JobOutcome:
        started = float(started_at if started_at is not None else self._now())
        validated = self.validated[job.name]
        budget = JobBudget.start(job.caps, self._monotonic)
        # the attempt is durable BEFORE anything runs: a crash or signal
        # leaves an in_progress record the next invocation turns into a
        # failure with backoff, never a silently due job
        self._mark_in_progress(job, started)
        workdir = Path(tempfile.mkdtemp(prefix=f"cct-refresh-{job.name}."))
        try:
            if job.kind == KIND_ROUTING_EVAL:
                outcome = self._run_routing_job(job, validated, budget, workdir)
            else:
                outcome = self._run_benchmark_job(job, validated, budget, workdir)
        finally:
            shutil.rmtree(workdir, ignore_errors=True)
        self._record(job, outcome, started)
        return outcome

    def _record(self, job: RefreshJob, outcome: JobOutcome, started: float) -> None:
        prev = record_for(self.state, job.name) or {}
        prev_failures = prev.get("consecutive_failures")
        failures_before = (
            int(prev_failures)
            if isinstance(prev_failures, int) and not isinstance(prev_failures, bool)
            else 0
        )
        if outcome.status == STATUS_OK:
            failures = 0
        else:
            failures = failures_before + 1
        next_due = next_due_after(job, started, outcome.status, failures)
        last_outcome: dict[str, Any]
        if outcome.evidence_set_id:
            last_outcome = {
                "kind": "evidence_set",
                "evidence_set_id": outcome.evidence_set_id,
                "existed": outcome.evidence_existed,
            }
            if outcome.evaluation_ok is False:
                last_outcome["evaluation_failed"] = True
        elif outcome.status == STATUS_OK and outcome.run_dir:
            last_outcome = {"kind": "benchmark_run", "run_dir": outcome.run_dir}
        elif outcome.partial_path:
            last_outcome = {
                "kind": "partial",
                "reason": outcome.partial_reason or outcome.reason,
                "path": outcome.partial_path,
            }
            if outcome.status == STATUS_FAILED:
                last_outcome["error"] = outcome.reason
        elif outcome.run_dir:
            last_outcome = {"kind": "failed_run", "run_dir": outcome.run_dir}
        else:
            last_outcome = {"kind": "failed", "reason": outcome.reason}
        jobs = self.state.setdefault("jobs", {})
        jobs[job.name] = {
            "last_attempt_at": iso_from_epoch(started),
            "last_status": outcome.status,
            "last_reason": outcome.reason,
            "last_elapsed_sec": outcome.elapsed_sec,
            "last_spend_usd": outcome.spend_usd,
            "last_spend_provenance": outcome.spend_provenance,
            "last_outcome": last_outcome,
            "last_provenance": dict(outcome.provenance),
            "consecutive_failures": failures,
            "next_due_at": iso_from_epoch(next_due),
        }
        save_state(self.state_path, self.state)

    def run(
        self,
        *,
        force: bool = False,
        only_job: Optional[str] = None,
        now: Optional[float] = None,
    ) -> list[tuple[RefreshJob, Optional[JobOutcome], bool]]:
        """Run every due job in config order (or all with ``force``).
        Returns (job, outcome or None when skipped, due) in config order."""
        self._reconcile_interrupted()
        results: list[tuple[RefreshJob, Optional[JobOutcome], bool]] = []
        for job in self.config.jobs:
            if only_job is not None and job.name != only_job:
                continue
            # each job's attempt time is its own start, not the start of
            # the whole multi-job refresh
            current = float(now if now is not None else self._now())
            due = job_is_due(job, record_for(self.state, job.name), current)
            if not due and not force:
                results.append((job, None, False))
                continue
            outcome = self.run_job(job, started_at=current)
            results.append((job, outcome, True))
        return results


# ── CLI ───────────────────────────────────────────────────────────────


def _repo_root() -> Path:
    env = os.environ.get("CCT_REPO_DIR")
    if env:
        return Path(env)
    return Path(__file__).resolve().parents[2]


def _format_estimate(plan: JobPlan) -> str:
    parts = []
    if plan.estimate_usd is None:
        parts.append("cost unknown (no prior run)")
    else:
        prov = f", {plan.estimate_provenance}" if plan.estimate_provenance else ""
        parts.append(f"cost ${plan.estimate_usd:.2f}{prov}")
    if plan.estimate_elapsed_sec is None:
        parts.append("duration unknown")
    else:
        parts.append(f"duration {plan.estimate_elapsed_sec:.1f}s")
    return " / ".join(parts)


def format_plan(plans: Sequence[JobPlan]) -> list[str]:
    if not plans:
        return ["no refresh jobs configured — nothing to run"]
    due_count = sum(1 for p in plans if p.due)
    lines = [f"Refresh plan — {len(plans)} job(s), {due_count} due:"]
    for plan in plans:
        job = plan.job
        status = "due now" if plan.due else f"not due (next {plan.next_due_at})"
        lines.append(
            f"  {job.name}  {job.kind}  {status}  "
            f"caps ${job.caps.cost_usd:.2f}/{job.caps.wall_clock_sec:.0f}s  "
            f"estimate: {_format_estimate(plan)}"
        )
    return lines


def format_outcome(job: RefreshJob, outcome: Optional[JobOutcome], due: bool) -> str:
    if outcome is None and not due:
        return f"  {job.name}: skipped (not due)"
    assert outcome is not None
    spend = f"${outcome.spend_usd:.2f}"
    if outcome.spend_provenance:
        spend += f" ({outcome.spend_provenance})"
    detail = f"spent {spend}, {outcome.elapsed_sec:.1f}s"
    if outcome.status == STATUS_OK:
        if outcome.evidence_set_id:
            extra = f"set {outcome.evidence_set_id}"
            if outcome.evidence_existed is not None:
                extra += f" (existed={str(outcome.evidence_existed).lower()})"
            if outcome.evaluation_ok is False:
                extra += " — calibration evaluation failed"
            return f"  {job.name}: ok — {extra}, {detail}"
        if outcome.run_dir:
            return f"  {job.name}: ok — run {outcome.run_dir}, {detail}"
        return f"  {job.name}: ok — {detail}"
    if outcome.status == STATUS_CAPPED:
        label = "no partial"
        if outcome.partial_path:
            p = Path(outcome.partial_path)
            label = p.name if p.is_dir() else p.parent.name
        return (
            f"  {job.name}: capped ({outcome.reason}) — partial {label}, {detail}"
        )
    reason = outcome.reason or "failed"
    partial = ""
    if outcome.partial_path:
        p = Path(outcome.partial_path)
        label = p.name if p.is_dir() else p.parent.name
        partial = f" — partial {label}"
    return f"  {job.name}: failed — {reason}, {detail}{partial}"


def run_cli(
    argv: Sequence[str],
    *,
    out: Any = None,
    err: Any = None,
    repo_root: Optional[Path] = None,
    config_path: Optional[Path] = None,
    state_path: Optional[Path] = None,
    lock_path: Optional[Path] = None,
    analytics_cfg: Any = None,
    executor_factory: Callable[..., RefreshExecutor] = RefreshExecutor,
    now: Callable[[], float] = now_epoch,
    monotonic: Callable[[], float] = time.monotonic,
) -> int:
    out = out if out is not None else sys.stdout
    err = err if err is not None else sys.stderr
    parser = argparse.ArgumentParser(
        prog="cct refresh",
        description=(
            "Run one capped refresh of routing calibration and benchmark "
            "evidence. Runs only jobs whose cadence has elapsed; no daemon."
        ),
    )
    parser.add_argument("--dry-run", action="store_true",
                        help="print the plan and estimates; write nothing")
    parser.add_argument("--force", action="store_true",
                        help="run every configured job regardless of cadence")
    parser.add_argument("--job", metavar="NAME",
                        help="run only the named configured job")
    args = parser.parse_args(list(argv))

    root = Path(repo_root) if repo_root is not None else _repo_root()
    st_path = Path(state_path) if state_path is not None else default_state_path()
    lk_path = Path(lock_path) if lock_path is not None else default_lock_path()
    cfg_path = Path(config_path) if config_path is not None else default_config_path()
    try:
        _refuse_unmigrated_home_entries(cfg_path, st_path, lk_path)
        config = load_refresh_config(config_path)
        if args.job is not None and config.job(args.job) is None:
            raise RefreshConfigError(
                f"--job {args.job!r}: no job with that name in {config.path}"
            )
        if analytics_cfg is None:
            from .config import load_config

            analytics_cfg = load_config()
        validated = validate_config(config, analytics_cfg, repo_root=root)
    except Exception as exc:  # noqa: BLE001 — config/state conditions, exit 2
        from .config import ConfigError

        if not isinstance(exc, (RefreshError, ConfigError, ValueError)):
            raise
        print(f"cct refresh: {exc}", file=err)
        return 2

    if not config.jobs:
        if args.dry_run:
            for line in format_plan([]):
                print(line, file=out)
        else:
            print("no refresh jobs configured — nothing to run", file=out)
        return 0

    if args.dry_run:
        try:
            state = load_state(st_path)
        except RefreshStateError as exc:
            print(f"cct refresh: {exc}", file=err)
            return 2
        plans = plan_jobs(config, state, now())
        if args.job is not None:
            plans = [p for p in plans if p.job.name == args.job]
        for line in format_plan(plans):
            print(line, file=out)
        return 0

    previous_sigterm = None
    try:
        previous_sigterm = signal.getsignal(signal.SIGTERM)
        signal.signal(signal.SIGTERM, _sigterm_handler)
    except (ValueError, OSError):
        previous_sigterm = None
    try:
        with refresh_lock(lk_path):
            # state is read only once the lock is held: a concurrent
            # invocation that read just before this one finished must
            # never act on the stale copy
            state = load_state(st_path)
            executor = executor_factory(
                config, analytics_cfg, validated, state,
                repo_root=root, state_path=st_path, now=now, monotonic=monotonic,
            )
            results = executor.run(
                force=args.force, only_job=args.job,
            )
    except _Terminated:
        print("cct refresh: terminated", file=err)
        return 143
    except KeyboardInterrupt:
        print("cct refresh: interrupted", file=err)
        return 130
    except RefreshBusyError as exc:
        print(f"cct refresh: {exc}", file=err)
        return 1
    except RefreshStateError as exc:
        print(f"cct refresh: {exc}", file=err)
        return 2
    except RefreshError as exc:
        print(f"cct refresh: {exc}", file=err)
        return 1
    finally:
        if previous_sigterm is not None:
            try:
                signal.signal(signal.SIGTERM, previous_sigterm)
            except (ValueError, OSError):
                pass
    for job, outcome, due in results:
        print(format_outcome(job, outcome, due), file=out)
    failed = any(
        outcome is not None and outcome.status != STATUS_OK
        for _, outcome, _ in results
    )
    return 1 if failed else 0


def main(argv: Optional[Sequence[str]] = None) -> int:
    return run_cli(sys.argv[1:] if argv is None else argv)


if __name__ == "__main__":  # pragma: no cover
    raise SystemExit(main())
