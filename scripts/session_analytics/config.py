# session_analytics.config — config loading (no hardcoded structured data).
#
# Schema defaults live in config_data/defaults.json (and the sibling map
# files), NOT as literals in source. User configuration is a single repo-root
# ``.env`` — the SAME file the CLI and the Studio config page read and write,
# so there is one source of truth. The loader layers, lowest → highest:
#
#   defaults.json  <  ~/.cct/session-analytics.json  <  repo-root .env  <  real env vars  <  CLI args
#
# (.env only fills gaps a real environment variable hasn't already set, the
# conventional dotenv precedence.)

from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass, field
from importlib import resources
from pathlib import Path
from typing import Any, Mapping, Optional

from . import constants as C
from .home import ENV_HOME, cct_home, cct_home_path, legacy_home, unmigrated_note

# Raised for invalid configuration: a bad value in the environment, a malformed
# .env, a defaults file that cannot be parsed. It subclasses ValueError so existing
# callers keep working, and it is specific so main() can turn it into a usage error
# without swallowing a ValueError from a handler bug.
class ConfigError(ValueError):
    """Invalid configuration: the user must fix a value, not a bug report."""

# Env vars / .env keys (presence-checked, never logged for secrets).
# The database key is CCT_SA_DB. It was CCT_SA_DSN until 2026-09 ("what
# does DSN stand for?" — the owner's first-contact finding); the old name
# is still READ so an existing .env keeps working, and is rewritten to
# the new name the next time the file is saved.
ENV_DB = "CCT_SA_DB"
ENV_DSN_LEGACY = "CCT_SA_DSN"
#: Kept as an alias for callers that import the old constant.
ENV_DSN = ENV_DB
# Developer identity (Slice B1, #187). Spec-mandated name (not CCT_SA_).
ENV_DEVELOPER_ID = "CCT_DEVELOPER_ID"
ENV_KUZU_PATH = "CCT_SA_KUZU_PATH"
ENV_BENCHMARK_RUNS_ROOT = "CCT_SA_BENCHMARK_RUNS_ROOT"
# #371 A4: the ledger harness-stamp.sh appends to. The SAME name the hook
# honours (no CCT_SA_ prefix: the hook is not analytics), so one override
# moves both the writer and the reader.
ENV_HARNESS_STAMPS = "CCT_HARNESS_STAMPS"
#: auto_build.ledger_root (#190 §12): the .cct directory the auto-build
#: driver writes ledgers under; relative = against the repository root.
ENV_AUTO_BUILD_ROOT = "CCT_SA_AUTO_BUILD_ROOT"
ENV_AUTO_BUILD_ACTIVE_WINDOW = "CCT_SA_AUTO_BUILD_ACTIVE_WINDOW"
ENV_REDACTION = "CCT_SA_REDACTION"
ENV_OLLAMA_URL = "CCT_SA_OLLAMA_URL"
ENV_JUDGE_BACKEND = "CCT_SA_JUDGE_BACKEND"
ENV_JUDGE_MODEL = "CCT_SA_JUDGE_MODEL"
ENV_JUDGE_BASE_URL = "CCT_SA_JUDGE_BASE_URL"
ENV_JUDGE_API_KEY = "CCT_SA_JUDGE_API_KEY"
ENV_JUDGE_WORKERS = "CCT_SA_JUDGE_WORKERS"
ENV_EMBED_BACKEND = "CCT_SA_EMBED_BACKEND"
ENV_EMBED_MODEL = "CCT_SA_EMBED_MODEL"
ENV_EMBED_INPUT_CAP = "CCT_SA_EMBED_INPUT_CAP"
ENV_EMBED_WORKERS = "CCT_SA_EMBED_WORKERS"
ENV_NOISE_MIN_TURNS = "CCT_SA_NOISE_MIN_TURNS"
ENV_NOISE_MIN_DURATION = "CCT_SA_NOISE_MIN_DURATION_SECONDS"
ENV_NOISE_PATH_PATTERNS = "CCT_SA_NOISE_PATH_PATTERNS"   # comma-separated
ENV_IDLE_CUTOFF = "CCT_SA_SESSIONS_IDLE_CUTOFF_SECONDS"
ENV_SIMILARITY_THRESHOLD = "CCT_SA_SIMILARITY_THRESHOLD"
ENV_TEAM_ACTIVE_WINDOW = "CCT_SA_TEAM_ACTIVE_WINDOW"
ENV_BUDGET_TEAM_DAILY = "CCT_SA_BUDGET_TEAM_DAILY_USD"
ENV_BUDGET_TEAM_MONTHLY = "CCT_SA_BUDGET_TEAM_MONTHLY_USD"
ENV_BUDGET_DEVELOPER_DAILY = "CCT_SA_BUDGET_DEVELOPER_DAILY_USD"
ENV_BUDGET_PROJECT_DAILY = "CCT_SA_BUDGET_PROJECT_DAILY_USD"
ENV_RUNAWAY_RECENT_MINUTES = "CCT_SA_RUNAWAY_RECENT_MINUTES"
ENV_RUNAWAY_MAX_TURNS_RECENT = "CCT_SA_RUNAWAY_MAX_TURNS_RECENT"
ENV_RUNAWAY_RECENT_TURNS = "CCT_SA_RUNAWAY_RECENT_TURNS"
ENV_RUNAWAY_MAX_ERROR_SHARE = "CCT_SA_RUNAWAY_MAX_ERROR_SHARE"
ENV_RUNAWAY_MIN_TURNS_FOR_ERROR_SHARE = "CCT_SA_RUNAWAY_MIN_TURNS_FOR_ERROR_SHARE"
ENV_RUNAWAY_MAX_COST_RECENT = "CCT_SA_RUNAWAY_MAX_COST_RECENT_USD"
#: team.aliases as `id=Name,id2=Name` (team-developer-aliases). Deliberately
#: NOT in ENV_KEYS/TEAM_ENV_KEYS: editing aliases from the Settings page is
#: out of scope, so the page must not offer a half-working field.
ENV_TEAM_ALIASES = "CCT_SA_TEAM_ALIASES"
#: The Settings page's Team group (env keys the page can edit).
TEAM_ENV_KEYS = (
    ENV_TEAM_ACTIVE_WINDOW, ENV_BUDGET_TEAM_DAILY, ENV_BUDGET_TEAM_MONTHLY,
    ENV_BUDGET_DEVELOPER_DAILY, ENV_BUDGET_PROJECT_DAILY,
)
ENV_SIMILARITY_TOP_K = "CCT_SA_SIMILARITY_TOP_K"
ENV_SOURCE_PREFIX = "CCT_SA_SOURCE_"  # + COPILOT (e.g. CCT_SA_SOURCE_CLAUDE_CODE)
# Routing-shadow (#261): evidence roots are SERVER-SIDE configuration —
# the API never serves the raw paths (only {configured, root_count}).
ENV_ROUTING_EVIDENCE_ROOTS = "CCT_SA_ROUTING_EVIDENCE_ROOTS"  # os.pathsep-separated
ENV_CALIBRATION_PREFIX = "CCT_SA_CALIBRATION_"


_WINDOWS_ABSOLUTE = re.compile(r"^(?:[A-Za-z]:[\\/]|(?:\\\\|//)[^\\/])")


def shared_ledger_path(value: str, *, windows: bool) -> str:
    absolute = bool(_WINDOWS_ABSOLUTE.match(value)) if windows else value.startswith("/")
    if absolute:
        return value
    example = "C:/Users/you/.cct/harness-stamps.jsonl" if windows else "/home/you/.cct/harness-stamps.jsonl"
    raise ConfigError(
        f"{ENV_HARNESS_STAMPS}={value!r} would send the hook and Session Analytics "
        f"to different files. Set it to an absolute path such as {example}; "
        "a ~, a relative path, or on Windows a path without a drive "
        "(/tmp/..., /c/...) means different folders to Bash and to Python."
    )


def _coerce_like(template: Any, raw: str) -> Any:
    """Coerce an env override to the defaults-file value's type — a
    threshold stays numeric, a path stays a string; an uncoercible
    override raises rather than silently changing type."""
    if isinstance(template, bool):
        return raw.lower() in ("1", "true", "yes")
    try:
        if isinstance(template, int):
            return int(raw)
        if isinstance(template, float):
            return float(raw)
    except ValueError:
        kind = "an integer" if isinstance(template, int) else "a number"
        raise ConfigError(f"expected {kind}, got {raw!r}") from None
    return raw


def _int_setting(name: str, raw: Any) -> int:
    """An integer setting from env or config; a value that is not one is the
    user's configuration error (#450), named, not a ValueError traceback."""
    try:
        return int(str(raw))
    except (TypeError, ValueError):
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from None


# Keys the Studio config page exposes (order = display order). Secret-bearing
# keys are flagged so the API masks them.
ENV_KEYS = (
    ENV_DB, ENV_KUZU_PATH, ENV_BENCHMARK_RUNS_ROOT, ENV_AUTO_BUILD_ROOT, ENV_REDACTION,
    ENV_TEAM_ACTIVE_WINDOW, ENV_BUDGET_TEAM_DAILY, ENV_BUDGET_TEAM_MONTHLY,
    ENV_BUDGET_DEVELOPER_DAILY, ENV_BUDGET_PROJECT_DAILY,
    ENV_JUDGE_BACKEND, ENV_JUDGE_MODEL, ENV_JUDGE_BASE_URL, ENV_JUDGE_API_KEY,
    ENV_JUDGE_WORKERS, ENV_OLLAMA_URL, ENV_EMBED_BACKEND, ENV_EMBED_MODEL,
    ENV_DEVELOPER_ID,
)
SECRET_ENV_KEYS = frozenset({ENV_JUDGE_API_KEY})

_CONFIG_PACKAGE = "session_analytics.config_data"
_DEFAULTS_FILE = "defaults.json"
_USER_CONFIG_NAME = "session-analytics.json"
# None = resolve through the CCT home at load time; tests patch a Path here.
_USER_CONFIG: Path | None = None


def _user_config_path() -> Path:
    """~/.cct/session-analytics.json; resolved at load time, never at import."""
    if _USER_CONFIG is not None:
        return _USER_CONFIG
    return cct_home_path(_USER_CONFIG_NAME)

# Repo root = …/scripts/session_analytics/config.py → parents[2].
REPO_ROOT = Path(__file__).resolve().parents[2]
ENV_FILE = REPO_ROOT / ".env"


# ── judge config ───────────────────────────────────────────────────────


@dataclass(frozen=True)
class JudgeConfig:
    """Judge resolution. ``model == ""`` means 'use the backend's native
    default model' — for the default ollama judge that is llama3; for the
    opt-in claude-code judge it is Claude Code's own default (Opus 4.8
    today)."""

    override: Optional[tuple[str, str]]            # explicit (backend, model) from .env/env — global
    by_copilot: Mapping[str, tuple[str, str]]      # per-copilot judge mapping
    default: tuple[str, str]                       # global fallback
    workers: int
    ollama_url: str
    base_url: str                                  # OpenAI-compatible (LM Studio/vLLM/OpenAI/Azure)
    api_key: str

    def resolve(self, copilot: Optional[str] = None) -> tuple[str, str]:
        """The (backend, model) to judge ``copilot`` with. An explicit
        .env/env override wins globally; else the copilot's mapped judge;
        else the global default."""
        if self.override is not None:
            return self.override
        if copilot and copilot in self.by_copilot:
            return self.by_copilot[copilot]
        return self.default

    # Back-compat convenience for the global default.
    @property
    def backend(self) -> str:
        return self.resolve(None)[0]

    @property
    def model(self) -> str:
        return self.resolve(None)[1]


@dataclass(frozen=True)
class EmbeddingConfig:
    """Embedding pass resolution (#285, E2 slice 1).

    ``model == ""`` delegates to the backend's default model — but what
    the ENVELOPE stores is always the backend-RESOLVED identity, never
    this configured string (FR-5): a request is not serving evidence.
    """

    backend: str
    model: str
    ollama_url: str
    input_cap_chars: int
    workers: int


def _sim_threshold(value: Any) -> float:
    """similarity.threshold: a finite number in [-1.0, 1.0] — the
    range cosine can produce. Booleans and non-finite values refuse."""
    if isinstance(value, bool):
        raise ConfigError(
            f"similarity.threshold must be a number, got boolean {value!r}")
    try:
        f = float(value)
    except (TypeError, ValueError):
        raise ConfigError(
            f"similarity.threshold {value!r} is not a number") from None
    import math as _math
    if not _math.isfinite(f):
        raise ConfigError(
            f"similarity.threshold {value!r} is not finite — NaN/inf "
            f"would silently empty or saturate every neighbor set")
    if not (-1.0 <= f <= 1.0):
        raise ConfigError(
            f"similarity.threshold {f} is outside [-1.0, 1.0], the "
            f"range cosine similarity can produce")
    return f


def _sim_top_k(value: Any) -> int:
    """similarity.top_k: a positive integer. Booleans, fractional
    values, and non-positive values refuse — int() would silently
    turn True into 1 and 1.9 into 1."""
    if isinstance(value, bool):
        raise ConfigError(
            f"similarity.top_k must be an integer, got boolean {value!r}")
    if isinstance(value, int):
        k = value
    elif isinstance(value, str):
        try:
            k = int(value, 10)
        except ValueError:
            raise ConfigError(
                f"similarity.top_k {value!r} is not an integer") from None
    elif isinstance(value, float):
        raise ConfigError(
            f"similarity.top_k {value!r} has a fractional type — an "
            f"integer count is required, not truncated")
    else:
        raise ConfigError(f"similarity.top_k {value!r} is not an integer")
    if k <= 0:
        raise ConfigError(f"similarity.top_k must be positive, got {k}")
    return k


@dataclass(frozen=True)
class NoiseConfig:
    """sessions.noise (#307): what lists and aggregates EXCLUDE by
    default, decided at query time so a threshold change never needs a
    re-ingest. A session is noise when it has fewer than ``min_turns``
    turns, lasted under ``min_duration_seconds`` (wall clock, first entry
    to last), or its project path contains any of ``path_patterns`` (probe
    runs in temp dirs)."""

    min_turns: int
    min_duration_seconds: int
    path_patterns: tuple[str, ...]


@dataclass(frozen=True)
class BudgetsConfig:
    """team.budgets (#174 D): USD ceilings, None = no budget for that
    scope. Team/day and team/month over everyone; developer and
    project per day."""

    team_daily_usd: Optional[float]
    team_monthly_usd: Optional[float]
    developer_daily_usd: Optional[float]
    project_daily_usd: Optional[float]

    def any_set(self) -> bool:
        return any(v is not None for v in (
            self.team_daily_usd, self.team_monthly_usd, self.developer_daily_usd, self.project_daily_usd))


@dataclass(frozen=True)
class RunawayConfig:
    """team.runaway (#174 D): a session whose newest turn is within
    ``recent_minutes`` is a runaway when its turns in that time exceed
    ``max_turns_recent``, or its error share over the last
    ``recent_turns`` turns exceeds ``max_error_share`` (given at least
    ``min_turns_for_error_share`` of them), or its priced cost in that
    time exceeds ``max_cost_recent_usd``."""

    recent_minutes: int
    max_turns_recent: int
    recent_turns: int
    max_error_share: float
    min_turns_for_error_share: int
    max_cost_recent_usd: float


@dataclass(frozen=True)
class TeamConfig:
    """team.* (#174): a heartbeat within ``active_window_seconds`` of now
    makes a developer "active" on the Team tab — last-seen semantics,
    never an alive/dead verdict — plus the budgets and runaway
    thresholds the alerts evaluate.

    ``aliases`` maps a developer id to the display name it belongs
    under; ids sharing a name are one person and fold into one row at
    read time (team-developer-aliases). The store is never rewritten."""

    active_window_seconds: int
    budgets: BudgetsConfig
    runaway: RunawayConfig
    aliases: Mapping[str, str]


@dataclass(frozen=True)
class AutoBuildConfig:
    """auto_build.* (#190 §12): where the auto-build driver's ledgers are
    read from — ``ledger_root`` resolved against the repository root when
    relative, with ``auto-build/`` and ``auto-build-archive/`` beneath it —
    and how recent a ``state.json`` write still counts as a live run.
    ``evidence_max_bytes`` caps the text one evidence request returns
    (the review view of a run, #532)."""

    ledger_root: str
    active_window_seconds: int
    evidence_max_bytes: int


@dataclass(frozen=True)
class SimilarityConfig:
    """Similarity pass knobs (#287). Scores at or above ``threshold``
    are edge-eligible; each session keeps its ``top_k`` best."""

    threshold: float
    top_k: int


@dataclass(frozen=True)
class ProjectOverride:
    """One ``projects.<key>`` entry: a per-project redaction/ingest override.

    ``trace_archive`` (E10 Slice A, #98) is the EXPLICIT opt-in for full-text
    trace archiving — False by default everywhere; there is deliberately no
    global enable flag.
    """

    redaction_mode: Optional[str] = None
    ingest: str = C.INGEST_ON
    trace_archive: bool = False


@dataclass(frozen=True)
class ProjectIdRule:
    """One ``project_ids[]`` entry: a substring-match rule. A session whose
    cwd contains ``match`` has its settings read under ``id``, as well as
    under its git repo root (ingest/project_key.py)."""

    match: str
    id: str


@dataclass(frozen=True)
class AnalyticsConfig:
    sources: Mapping[str, str]
    dsn: str
    kuzu_path: str
    #: The benchmark harness's runs directory; blank = the "Link
    #: benchmark runs" step is skipped. Expanded, never validated here
    #: (the step reports a missing directory as its failure reason).
    benchmark_runs_root: str
    #: #371 A4: the harness-stamp ledger the Claude Code adapter joins at
    #: ingest. Environment-only (CCT_HARNESS_STAMPS, the same name the
    #: hook honours) or the default ~/.cct/harness-stamps.jsonl — never a
    #: JSON key, which the hook could not see. A missing file is a no-op
    #: (every session unstamped), never an error.
    harness_stamps_path: str
    redaction_mode: str
    judge: JudgeConfig
    embedding: "EmbeddingConfig"
    similarity: "SimilarityConfig"
    team: "TeamConfig"
    noise: "NoiseConfig"
    pricing: "PricingConfig"
    auto_build: "AutoBuildConfig"
    idle_cutoff_seconds: int
    projects: Mapping[str, ProjectOverride] = field(default_factory=dict)
    project_id_rules: tuple[ProjectIdRule, ...] = field(default_factory=tuple)
    raw: Mapping[str, Any] = field(default_factory=dict)
    # Slice B1 (#187): identity inputs resolved through THIS loader's
    # documented layering (real env > repo .env; config files), consumed by
    # identity.derive_developer_id — never an os.environ bypass.
    developer_id_env: Optional[str] = None
    developer_id_cfg: Optional[str] = None
    #: Routing-shadow (#261): E1 evidence-set roots. Server-side only;
    #: /api/settings exposes a sanitized {configured, root_count} shape.
    routing_evidence_roots: tuple[str, ...] = ()
    #: routing-calibration (#266): the calibration policy block —
    #: thresholds, classifier parameters, the analytics-owned output
    #: root, and the operator's current policy source. Values come from
    #: the layered config (defaults.json < user config < env), never
    #: from code.
    routing_calibration: Mapping[str, Any] = field(default_factory=dict)

    def source_root(self, copilot: str) -> Optional[Path]:
        raw = self.sources.get(copilot)
        if not raw:
            return None
        return Path(raw).expanduser()


# ── pricing config (E5 cost tracking) ───────────────────────────────────


@dataclass(frozen=True)
class ModelRate:
    """One model's per-1M-token rates, versioned by ``effective_date``.

    ``effective_date`` doubles as the price version recorded per turn
    (``copilot_turn.cost_price_version``) — see D-units/versioning in
    specs/session-analytics-cost-tracking/plan.md.
    """

    currency: str
    effective_date: str
    input: float
    output: float
    cache_read: float
    cache_write: float


@dataclass(frozen=True)
class PricingConfig:
    """The price table. Empty when no ``pricing`` block is configured —
    that is the regression-safe "cost stays NULL for everything" state."""

    models: Mapping[str, ModelRate] = field(default_factory=dict)

    def rate_for(self, model: Optional[str]) -> Optional[ModelRate]:
        if not model:
            return None
        return self.models.get(model)


# ── .env file I/O (shared by CLI setup + the Studio config page) ────────


def parse_env_file(path: Optional[Path] = None) -> dict[str, str]:
    """Parse a minimal ``KEY=VALUE`` .env (stdlib only). Ignores comments
    and blank lines; strips surrounding quotes. Default: ``ENV_FILE``."""
    path = path or ENV_FILE
    out: dict[str, str] = {}
    if not path.is_file():
        return out
    for line in path.read_text(encoding="utf-8").splitlines():
        s = line.strip()
        if not s or s.startswith("#") or "=" not in s:
            continue
        key, _, val = s.partition("=")
        key = key.strip()
        val = val.strip().strip('"').strip("'")
        if key:
            out[key] = val
    return out


def write_env_file(values: Mapping[str, str], path: Optional[Path] = None) -> None:
    """Write the analyzer's keys to ``.env`` (creating it), preserving any
    unrelated keys already present. Default: ``ENV_FILE``."""
    path = path or ENV_FILE
    existing = parse_env_file(path)
    existing.update({k: v for k, v in values.items() if v is not None})
    lines = [
        "# session-analytics configuration (shared by the CLI and the Studio).",
        "# Written by `session-analytics setup` or the Studio Settings page.",
        "# This file may contain secrets (e.g. an external-LLM API key) — it is",
        "# gitignored; do not commit it.",
        "",
    ]
    # The old database key is folded into the new one, never written back:
    # two keys naming one store is how a file ends up lying about itself.
    if ENV_DSN_LEGACY in existing:
        legacy = existing.pop(ENV_DSN_LEGACY)
        existing.setdefault(ENV_DB, legacy)
    for key in ENV_KEYS:
        if key in existing:
            lines.append(f"{key}={existing.pop(key)}")
    for key, val in existing.items():  # any extra/unknown keys preserved
        lines.append(f"{key}={val}")
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(0o600)  # may hold secrets (API keys, DSN passwords) — owner-only


def is_initialized() -> bool:
    """First-run detection: True once a .env exists."""
    return ENV_FILE.is_file()


# ── loading ────────────────────────────────────────────────────────────


def _load_json_text(text: str) -> dict[str, Any]:
    data = json.loads(text) if text.strip() else {}
    if not isinstance(data, dict):
        raise ConfigError("config root must be a mapping")
    return data


def _read_defaults() -> dict[str, Any]:
    text = resources.files(_CONFIG_PACKAGE).joinpath(_DEFAULTS_FILE).read_text(encoding="utf-8")
    return _load_json_text(text)


def _deep_merge(base: dict[str, Any], over: Mapping[str, Any]) -> dict[str, Any]:
    out = dict(base)
    for k, v in over.items():
        if isinstance(v, Mapping) and isinstance(out.get(k), dict):
            out[k] = _deep_merge(out[k], v)
        else:
            out[k] = v
    return out


def _spec_tuple(d: Any, fallback: tuple[str, str]) -> tuple[str, str]:
    if isinstance(d, Mapping):
        return (str(d.get("backend") or fallback[0]), str(d.get("model") or ""))
    return fallback


def _load_pricing(data: Mapping[str, Any]) -> PricingConfig:
    """Parse + validate the ``pricing`` block. No block / empty block →
    an empty ``PricingConfig`` (cost stays NULL everywhere — regression-safe).

    Raises ``ValueError`` if the table mixes currencies (no normalization is
    performed — a mixed table is rejected outright at load, per FR-1)."""
    pdata = data.get(C.CFG_PRICING)
    if not isinstance(pdata, Mapping):
        return PricingConfig()

    raw_models = pdata.get(C.CFG_PRICING_MODELS)
    if not isinstance(raw_models, Mapping):
        return PricingConfig()

    models: dict[str, ModelRate] = {}
    currencies: set[str] = set()
    for model_id, entry in raw_models.items():
        if not isinstance(entry, Mapping):
            raise ConfigError(f"pricing.models[{model_id!r}] must be a mapping of rates")
        currency = str(entry.get(C.CFG_PRICE_CURRENCY) or "")
        if not currency:
            raise ConfigError(f"pricing.models[{model_id!r}] is missing 'currency'")
        currencies.add(currency)
        # effective_date is the price version stamped into
        # copilot_turn.cost_price_version; a blank version would break the
        # audit/reproducibility guarantee (FR-1/FR-3), so require it.
        effective_date = str(entry.get(C.CFG_PRICE_EFFECTIVE_DATE) or "")
        if not effective_date:
            raise ConfigError(f"pricing.models[{model_id!r}] is missing 'effective_date'")

        # Rate values must be present + numeric + non-negative. A missing or
        # misspelled rate key must NOT silently become 0 (that would price
        # those tokens free and understate cost with no error) — an explicit
        # 0.0 is allowed, an absent key is not.
        def _rate(field_key: str) -> float:
            if field_key not in entry:
                raise ConfigError(
                    f"pricing.models[{model_id!r}] is missing rate {field_key!r}"
                )
            try:
                val = float(entry[field_key])
            except (TypeError, ValueError):
                raise ConfigError(
                    f"pricing.models[{model_id!r}] rate {field_key!r} is not a "
                    f"number: {entry[field_key]!r}"
                )
            if val < 0:
                raise ConfigError(
                    f"pricing.models[{model_id!r}] rate {field_key!r} is negative"
                )
            return val

        models[str(model_id)] = ModelRate(
            currency=currency,
            effective_date=effective_date,
            input=_rate(C.CFG_PRICE_INPUT),
            output=_rate(C.CFG_PRICE_OUTPUT),
            cache_read=_rate(C.CFG_PRICE_CACHE_READ),
            cache_write=_rate(C.CFG_PRICE_CACHE_WRITE),
        )

    if len(currencies) > 1:
        raise ConfigError(
            f"pricing table mixes currencies {sorted(currencies)!r} without "
            "normalization; a price table must use a single currency"
        )

    return PricingConfig(models=models)


def _load_projects(
    data: Mapping[str, Any],
) -> tuple[dict[str, ProjectOverride], tuple[ProjectIdRule, ...]]:
    """Parse + validate the ``projects`` / ``project_ids`` blocks. Absent or
    non-mapping/non-list blocks resolve to empty ({}, ()) — the
    regression-safe "every session ingests with the global redaction_mode"
    state (FR-6)."""
    projects: dict[str, ProjectOverride] = {}
    pdata = data.get(C.CFG_PROJECTS)
    if isinstance(pdata, Mapping):
        for key, entry in pdata.items():
            if not isinstance(entry, Mapping):
                raise ConfigError(f"projects[{key!r}] must be a mapping")

            mode = entry.get(C.CFG_REDACTION)
            if mode is not None and mode not in C.REDACTION_MODES:
                raise ConfigError(
                    f"projects[{key!r}]: invalid redaction mode {mode!r}; "
                    f"expected one of {C.REDACTION_MODES}"
                )

            ingest_val = entry.get(C.CFG_PROJECT_INGEST, C.INGEST_ON)
            if ingest_val not in C.INGEST_MODES:
                raise ConfigError(
                    f"projects[{key!r}]: invalid ingest mode {ingest_val!r}; "
                    f"expected one of {C.INGEST_MODES}"
                )

            # E10 Slice A (#98): explicit opt-in only — a real boolean, never
            # a truthy coercion ("true"/1 would silently widen the privacy
            # surface; reject them loudly instead).
            trace_archive = entry.get(C.CFG_PROJECT_TRACE_ARCHIVE, False)
            if not isinstance(trace_archive, bool):
                raise ConfigError(
                    f"projects[{key!r}]: {C.CFG_PROJECT_TRACE_ARCHIVE} must be "
                    f"a boolean, got {trace_archive!r}"
                )

            projects[str(key)] = ProjectOverride(
                redaction_mode=mode, ingest=ingest_val, trace_archive=trace_archive
            )

    rules: list[ProjectIdRule] = []
    idata = data.get(C.CFG_PROJECT_IDS)
    if isinstance(idata, list):
        for entry in idata:
            if not isinstance(entry, Mapping):
                raise ConfigError("project_ids[] entries must be mappings")
            match = entry.get(C.CFG_PROJECT_ID_MATCH)
            pid = entry.get(C.CFG_PROJECT_ID_ID)
            if not isinstance(match, str) or not match:
                raise ConfigError("project_ids[] entry is missing non-empty 'match'")
            if not isinstance(pid, str) or not pid:
                raise ConfigError("project_ids[] entry is missing non-empty 'id'")
            rules.append(ProjectIdRule(match=match, id=pid))

    return projects, tuple(rules)


def _developer_id_cfg(data: Mapping[str, Any]) -> Optional[str]:
    """The `developer_id` config key; a wrong TYPE is a config error (raises,
    matching the package's other config blocks) — never coerced into a
    fabricated id (PR #188 review B-10)."""
    value = data.get(C.CFG_DEVELOPER_ID)
    if value is None:
        return None
    if not isinstance(value, str):
        raise ConfigError(
            f"config '{C.CFG_DEVELOPER_ID}' must be a string, got {type(value).__name__}"
        )
    return value


def _load_auto_build(data: Mapping[str, Any], env) -> AutoBuildConfig:
    """auto_build.* from the data file, env on top. The root is kept as
    written (expanded, not resolved): the reader resolves a relative
    root against the repository root and reports a missing directory
    as a page state, never as a load failure."""
    block = data.get(C.CFG_AUTO_BUILD) or {}
    raw_root = env(ENV_AUTO_BUILD_ROOT) or block.get(C.CFG_AUTO_BUILD_LEDGER_ROOT) or ""
    root = str(Path(str(raw_root)).expanduser()) if raw_root else ""
    raw_window = env(ENV_AUTO_BUILD_ACTIVE_WINDOW) or block.get(C.CFG_AUTO_BUILD_ACTIVE_WINDOW)
    try:
        window = int(str(raw_window))
    except (TypeError, ValueError):
        raise ConfigError(
            f"{C.CFG_AUTO_BUILD}.{C.CFG_AUTO_BUILD_ACTIVE_WINDOW} must be an integer, got {raw_window!r}") from None
    if window <= 0:
        raise ConfigError(f"{C.CFG_AUTO_BUILD}.{C.CFG_AUTO_BUILD_ACTIVE_WINDOW} must be positive, got {window}")
    raw_max = block.get(C.CFG_AUTO_BUILD_EVIDENCE_MAX_BYTES)
    if isinstance(raw_max, bool) or not isinstance(raw_max, int) or raw_max <= 0:
        raise ConfigError(
            f"{C.CFG_AUTO_BUILD}.{C.CFG_AUTO_BUILD_EVIDENCE_MAX_BYTES} must be a positive integer, got {raw_max!r}")
    return AutoBuildConfig(ledger_root=root, active_window_seconds=window, evidence_max_bytes=raw_max)


def _load_team(data: Mapping[str, Any], env) -> TeamConfig:
    """team.* from the data file, env on top. Every value refuses
    loudly when malformed, naming the key: a budget that silently
    became None would never alert."""
    block = data.get(C.CFG_TEAM) or {}

    def positive_int(name: str, raw: Any) -> int:
        try:
            value = int(str(raw))
        except (TypeError, ValueError):
            raise ConfigError(f"{C.CFG_TEAM}.{name} must be an integer, got {raw!r}") from None
        if value <= 0:
            raise ConfigError(f"{C.CFG_TEAM}.{name} must be positive, got {value}")
        return value

    def budget(name: str, env_key: str) -> Optional[float]:
        raw = env(env_key)
        if raw is None or raw == "":
            raw = (block.get(C.CFG_TEAM_BUDGETS) or {}).get(name)
        if raw is None or raw == "":
            return None
        try:
            value = float(str(raw))
        except ValueError:
            raise ConfigError(f"{C.CFG_TEAM}.{C.CFG_TEAM_BUDGETS}.{name} must be a number of USD, got {raw!r}") from None
        if value != value or value < 0:  # nan or negative
            raise ConfigError(f"{C.CFG_TEAM}.{C.CFG_TEAM_BUDGETS}.{name} must be a non-negative number, got {raw!r}")
        return value

    def runaway(name: str, env_key: str, kind):
        raw = env(env_key)
        if raw is None or raw == "":
            raw = (block.get(C.CFG_TEAM_RUNAWAY) or {}).get(name)
        try:
            value = kind(str(raw))
        except (TypeError, ValueError):
            raise ConfigError(f"{C.CFG_TEAM}.{C.CFG_TEAM_RUNAWAY}.{name} must be a number, got {raw!r}") from None
        if value != value or value <= 0:
            raise ConfigError(f"{C.CFG_TEAM}.{C.CFG_TEAM_RUNAWAY}.{name} must be positive, got {raw!r}")
        return value

    def aliases() -> Mapping[str, str]:
        """team.aliases: the data file's mapping, or the env list on top.
        A malformed entry refuses loudly, naming the key — an alias that
        silently vanished would leave one person split across rows with
        no sign anything was wrong."""
        where = f"{C.CFG_TEAM}.{C.CFG_TEAM_ALIASES}"
        raw = env(ENV_TEAM_ALIASES)
        if raw is None:
            block_value = block.get(C.CFG_TEAM_ALIASES)
            if block_value is None:
                return {}
            if not isinstance(block_value, Mapping):
                raise ConfigError(
                    f"{where} must be a mapping of developer id to display "
                    f"name, got {block_value!r}")
            out: dict[str, str] = {}
            for dev, name in block_value.items():
                if not isinstance(dev, str) or not dev.strip() or not isinstance(name, str) or not name.strip():
                    raise ConfigError(
                        f"{where}: {dev!r}: {name!r} is not a developer id "
                        f"mapped to a non-empty display name")
                out[dev.strip()] = name.strip()
            return out
        # The env form is one line: `id=Name,id2=Name`.
        out = {}
        for entry in raw.split(","):
            dev, sep, name = entry.partition("=")
            dev, name = dev.strip(), name.strip()
            if not sep or not dev or not name:
                raise ConfigError(
                    f"{where}: {entry!r} is not 'id=Name' — {ENV_TEAM_ALIASES} "
                    f"is a comma-separated list of id=Name entries")
            out[dev] = name
        return out

    share = runaway(C.CFG_RUNAWAY_MAX_ERROR_SHARE, ENV_RUNAWAY_MAX_ERROR_SHARE, float)
    if share > 1:
        raise ConfigError(f"{C.CFG_TEAM}.{C.CFG_TEAM_RUNAWAY}.{C.CFG_RUNAWAY_MAX_ERROR_SHARE} is a share (0–1), got {share}")
    return TeamConfig(
        active_window_seconds=positive_int(
            C.CFG_TEAM_ACTIVE_WINDOW, env(ENV_TEAM_ACTIVE_WINDOW) or block.get(C.CFG_TEAM_ACTIVE_WINDOW)),
        budgets=BudgetsConfig(
            team_daily_usd=budget(C.CFG_BUDGET_TEAM_DAILY, ENV_BUDGET_TEAM_DAILY),
            team_monthly_usd=budget(C.CFG_BUDGET_TEAM_MONTHLY, ENV_BUDGET_TEAM_MONTHLY),
            developer_daily_usd=budget(C.CFG_BUDGET_DEVELOPER_DAILY, ENV_BUDGET_DEVELOPER_DAILY),
            project_daily_usd=budget(C.CFG_BUDGET_PROJECT_DAILY, ENV_BUDGET_PROJECT_DAILY),
        ),
        runaway=RunawayConfig(
            recent_minutes=runaway(C.CFG_RUNAWAY_RECENT_MINUTES, ENV_RUNAWAY_RECENT_MINUTES, int),
            max_turns_recent=runaway(C.CFG_RUNAWAY_MAX_TURNS_RECENT, ENV_RUNAWAY_MAX_TURNS_RECENT, int),
            recent_turns=runaway(C.CFG_RUNAWAY_RECENT_TURNS, ENV_RUNAWAY_RECENT_TURNS, int),
            max_error_share=share,
            min_turns_for_error_share=runaway(
                C.CFG_RUNAWAY_MIN_TURNS_FOR_ERROR_SHARE, ENV_RUNAWAY_MIN_TURNS_FOR_ERROR_SHARE, int),
            max_cost_recent_usd=runaway(C.CFG_RUNAWAY_MAX_COST_RECENT, ENV_RUNAWAY_MAX_COST_RECENT, float),
        ),
        aliases=aliases(),
    )


def _load_idle_cutoff(data: Mapping[str, Any], env) -> int:
    block = data.get(C.CFG_SESSIONS)
    name = f"{C.CFG_SESSIONS}.{C.CFG_SESSIONS_IDLE_CUTOFF}"
    if not isinstance(block, Mapping) or C.CFG_SESSIONS_IDLE_CUTOFF not in block:
        raise ConfigError(
            f"config has no '{name}'; defaults.json is the single source of the active-time cutoff")
    raw = env(ENV_IDLE_CUTOFF) or block.get(C.CFG_SESSIONS_IDLE_CUTOFF)
    if isinstance(raw, bool):
        raise ConfigError(f"{name} must be an integer, got boolean {raw!r}")
    try:
        seconds = int(str(raw))
    except (TypeError, ValueError):
        raise ConfigError(f"{name} must be an integer, got {raw!r}") from None
    if seconds <= 0:
        raise ConfigError(f"{name} must be positive, got {seconds}")
    return seconds


def _load_noise(data: Mapping[str, Any], env) -> NoiseConfig:
    """sessions.noise from the data file, env overrides on top. Same
    discipline as similarity: the data file is the ONLY source of
    defaults; a missing block or key refuses loudly, naming itself."""
    block = data.get(C.CFG_SESSIONS)
    ndata = block.get(C.CFG_SESSIONS_NOISE) if isinstance(block, Mapping) else None
    if not isinstance(ndata, Mapping):
        raise ConfigError(
            "config has no 'sessions.noise' block — defaults.json is the "
            "single source of noise defaults"
        )
    missing = [
        k for k in (C.CFG_NOISE_MIN_TURNS, C.CFG_NOISE_MIN_DURATION, C.CFG_NOISE_PATH_PATTERNS)
        if k not in ndata
    ]
    if missing:
        raise ConfigError(f"sessions.noise config is missing {', '.join(missing)}")

    def _count(key: str, env_key: str) -> int:
        raw = env(env_key)
        value = raw if raw is not None else ndata[key]
        if isinstance(value, bool):
            raise ConfigError(f"sessions.noise.{key} must be an integer, got boolean {value!r}")
        try:
            n = int(value)
        except (TypeError, ValueError):
            raise ConfigError(f"sessions.noise.{key} {value!r} is not an integer") from None
        if n < 0:
            raise ConfigError(f"sessions.noise.{key} must be >= 0, got {n}")
        return n

    raw_patterns = env(ENV_NOISE_PATH_PATTERNS)
    if raw_patterns is not None:
        patterns: Any = [p.strip() for p in raw_patterns.split(",")]
    else:
        patterns = ndata[C.CFG_NOISE_PATH_PATTERNS]
    if not isinstance(patterns, (list, tuple)) or not all(isinstance(p, str) for p in patterns):
        raise ConfigError("sessions.noise.path_patterns must be a list of strings")
    return NoiseConfig(
        min_turns=_count(C.CFG_NOISE_MIN_TURNS, ENV_NOISE_MIN_TURNS),
        min_duration_seconds=_count(C.CFG_NOISE_MIN_DURATION, ENV_NOISE_MIN_DURATION),
        path_patterns=tuple(p for p in patterns if p),
    )


def refuse_unmigrated(path: Path) -> None:
    """Stop on a path whose entry is still in the old home (#594): the
    defaults would stand in for a config that opts projects out, and a new
    store or graph would shadow the old one."""
    note = unmigrated_note(path)
    if note:
        raise ConfigError(note)


def refuse_old_home(key: str, path: Path) -> None:
    """Stop on an unmigrated store or graph, and on one named inside the old
    home. Setup before 2.1 wrote such a path into .env, and after a migrate
    opening it would create it there again, empty."""
    refuse_unmigrated(path)
    if os.environ.get(ENV_HOME):
        return
    legacy = legacy_home()
    real_home = Path(os.path.realpath(cct_home()))
    real_legacy = Path(os.path.realpath(legacy))
    # A legacy compatibility symlink that resolves to the active home is
    # not a separate old home: its paths are the active home's own paths.
    if real_legacy == real_home:
        return
    try:
        rel = Path(os.path.realpath(path)).relative_to(real_legacy)
    except ValueError:
        return
    moved = cct_home() / rel
    raise ConfigError(
        f"{path} is in the old home, which CCT no longer reads. "
        f"Move it with: cct home migrate, then use its new path, {moved} ({key} in .env)"
    )


def refuse_old_store(dsn: str) -> None:
    """``refuse_old_home`` for a SQLite DSN, wherever it was given."""
    from .relational.db import SQLITE_MEMORY, is_sqlite_dsn, sqlite_target

    if not is_sqlite_dsn(dsn):
        return
    target = sqlite_target(dsn)
    if target == SQLITE_MEMORY:
        return
    # sqlite3 resolves symlinks and ".." in physical order from the working
    # directory; refuse_old_home compares real paths, so pass the path as
    # given (not a lexically collapsed abspath).
    refuse_old_home(ENV_DB, Path(target))


def saved_dsn() -> str:
    """The DSN the saved configuration names (environment, .env, user
    config), without the old-home refusal, so Studio can tell a --db
    override apart from the saved store and keep the saved one testable."""
    data = _read_defaults()
    user_config = _user_config_path()
    if user_config.is_file():
        try:
            data = _deep_merge(data, _load_json_text(user_config.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            pass
    env_file = parse_env_file()
    for layer in (os.environ, env_file):
        for key in (ENV_DB, ENV_DSN_LEGACY):
            value = layer.get(key)
            if value:
                return str(value)
    return str(data.get(C.CFG_DSN) or "")


def load_config(
    *,
    dsn: Optional[str] = None,
    kuzu_path: Optional[str] = None,
    redaction_mode: Optional[str] = None,
    extra_overrides: Optional[Mapping[str, Any]] = None,
) -> AnalyticsConfig:
    """Resolve configuration with the documented precedence."""
    data = _read_defaults()
    user_config = _user_config_path()
    refuse_unmigrated(user_config)
    if user_config.is_file():
        try:
            user_data = _load_json_text(user_config.read_text(encoding="utf-8"))
        except json.JSONDecodeError as exc:
            raise ConfigError(
                f"{user_config}: not valid JSON (line {exc.lineno}, column {exc.colno}): {exc.msg}"
            ) from None
        data = _deep_merge(data, user_data)
    if extra_overrides:
        data = _deep_merge(data, extra_overrides)

    env_file = parse_env_file()

    def env(key: str) -> Optional[str]:
        # real environment wins over the .env file (conventional dotenv).
        v = os.environ.get(key)
        if v is not None and v != "":
            return v
        v = env_file.get(key)
        return v if v else None

    def env_db() -> Optional[str]:
        # The new and the old database key are ALIASES within each layer:
        # a process CCT_SA_DSN still beats a .env CCT_SA_DB, exactly as
        # a process CCT_SA_DB would. Resolving the new name across both
        # layers first would let a Settings save redirect a running
        # legacy-configured command to another store.
        for layer in (os.environ, env_file):
            for key in (ENV_DB, ENV_DSN_LEGACY):
                v = layer.get(key)
                if v:
                    return v
        return None

    # routing-shadow evidence roots: config-file list, env override
    # (os.pathsep-separated), CLI extra_overrides via the merged data
    roots_raw = data.get(C.CFG_ROUTING_EVIDENCE_ROOTS) or []
    roots_env = env(ENV_ROUTING_EVIDENCE_ROOTS)
    if roots_env:
        roots_raw = [r for r in roots_env.split(os.pathsep) if r]
    routing_evidence_roots = tuple(str(r) for r in roots_raw)

    # routing-calibration (#266): the nested block from the layered
    # data, with per-key env overrides CCT_SA_CALIBRATION_<KEY>.
    calibration = dict(data.get(C.CFG_ROUTING_CALIBRATION) or {})
    for key in list(calibration.keys()):
        ov = env(ENV_CALIBRATION_PREFIX + key.upper())
        if ov is not None:
            try:
                calibration[key] = _coerce_like(calibration[key], ov)
            except ValueError:
                raise ConfigError(
                    f"{ENV_CALIBRATION_PREFIX}{key.upper()}={ov!r} cannot "
                    f"be coerced to the type of the configured "
                    f"'{key}' value — refusing a silently mistyped "
                    f"calibration override"
                ) from None

    # sources (+ optional per-copilot env override CCT_SA_SOURCE_<COPILOT>)
    sources = dict(data.get(C.CFG_SOURCES) or {})
    for copilot in list(sources.keys()):
        ov = env(ENV_SOURCE_PREFIX + copilot.replace("-", "_").upper())
        if ov:
            sources[copilot] = ov

    resolved_dsn = dsn or env_db() or data.get(C.CFG_DSN) or ""
    refuse_old_store(resolved_dsn)
    resolved_kuzu = Path(
        kuzu_path or env(ENV_KUZU_PATH) or data.get(C.CFG_KUZU_PATH)
        or str(cct_home_path(C.KUZU_STORE_NAME))
    ).expanduser()
    if not resolved_kuzu.is_absolute():
        resolved_kuzu = Path(os.path.realpath(resolved_kuzu))
    # Kùzu refuses a directory ("Database path cannot be a directory"),
    # and a user who sets CCT_SA_KUZU_PATH=~/.cct means "keep the graph
    # there". Resolve a directory to the store file inside it instead of
    # letting the graph step crash.
    if resolved_kuzu.is_dir():
        resolved_kuzu = resolved_kuzu / C.KUZU_STORE_NAME
    # Validate the effective graph path (normalized and directory-expanded):
    # ~/.cct names ~/.cct/session-analytics-graph, which can shadow the old
    # graph just as the full path can.
    refuse_old_home(ENV_KUZU_PATH, resolved_kuzu)
    raw_runs_root = env(ENV_BENCHMARK_RUNS_ROOT) or data.get(C.CFG_BENCHMARK_RUNS_ROOT) or ""
    runs_root = str(Path(raw_runs_root).expanduser()) if raw_runs_root else ""
    stamps_override = os.environ.get(ENV_HARNESS_STAMPS)
    if not stamps_override:
        refuse_unmigrated(cct_home_path(C.HARNESS_STAMPS_FILENAME))
    harness_stamps_path = (
        shared_ledger_path(stamps_override, windows=os.name == "nt")
        if stamps_override
        else cct_home_path(C.HARNESS_STAMPS_FILENAME).as_posix()
    )
    resolved_redaction = (
        redaction_mode or env(ENV_REDACTION) or data.get(C.CFG_REDACTION) or C.REDACT_CODE
    )
    if resolved_redaction not in C.REDACTION_MODES:
        raise ConfigError(
            f"invalid redaction mode {resolved_redaction!r}; expected one of {C.REDACTION_MODES}"
        )

    jdata = dict(data.get(C.CFG_JUDGE) or {})
    default_spec = _spec_tuple(jdata.get(C.CFG_JUDGE_DEFAULT), ("ollama", ""))
    by_copilot = {
        str(k): _spec_tuple(v, default_spec)
        for k, v in (jdata.get(C.CFG_JUDGE_BY_COPILOT) or {}).items()
    }
    # An explicit judge backend in .env/env is a GLOBAL override. A model
    # alone (backend left at the packaged default in Settings) is one
    # too — for the default backend — or a chosen model would be
    # silently ignored.
    env_backend = env(ENV_JUDGE_BACKEND)
    env_model = env(ENV_JUDGE_MODEL) or ""
    if env_backend:
        override = (env_backend, env_model)
    elif env_model:
        override = (default_spec[0], env_model)
    else:
        override = None

    judge = JudgeConfig(
        override=override,
        by_copilot=by_copilot,
        default=default_spec,
        workers=_int_setting(ENV_JUDGE_WORKERS, env(ENV_JUDGE_WORKERS) or jdata.get(C.CFG_JUDGE_WORKERS) or 2),
        ollama_url=str(env(ENV_OLLAMA_URL) or jdata.get(C.CFG_OLLAMA_URL) or "http://localhost:11434"),
        base_url=str(env(ENV_JUDGE_BASE_URL) or jdata.get(C.CFG_JUDGE_BASE_URL) or ""),
        api_key=str(env(ENV_JUDGE_API_KEY) or ""),
    )

    # embedding (#285, FR-8): defaults.json is the ONLY source of the
    # embedding defaults. A structurally missing block or key is
    # REFUSED — reconstructing packaged defaults here would create a
    # second normative source beside the data file, which is the exact
    # config-discipline failure the house rules exist to prevent.
    #
    # Per-field precedence, highest first:
    #   CLI (the embedding block of extra_overrides, kept separately so
    #        the caller's direct value genuinely wins)
    #   > real env  > repo .env          (both via env())
    #   > merged config (defaults.json < ~/.cct/session-analytics.json)
    #
    # Values are read by key PRESENCE, never truthiness: model == ""
    # is a legitimate configured value (backend default model), not an
    # absence. The URL shares ENV_OLLAMA_URL with the judge: one local
    # Ollama is the operating assumption.
    edata = data.get(C.CFG_EMBEDDING)
    if not isinstance(edata, Mapping):
        raise ConfigError(
            "config has no 'embedding' block — defaults.json is the single "
            "source of embedding defaults, and the loader refuses to "
            "reconstruct them in code"
        )
    _embed_required = (
        C.CFG_EMBEDDING_BACKEND, C.CFG_EMBEDDING_MODEL, C.CFG_OLLAMA_URL,
        C.CFG_EMBEDDING_INPUT_CAP, C.CFG_EMBEDDING_WORKERS,
    )
    _embed_missing = [k for k in _embed_required if k not in edata]
    if _embed_missing:
        raise ConfigError(
            f"embedding config is missing {', '.join(_embed_missing)} — "
            f"defaults.json is the single source of embedding defaults"
        )
    _embed_cli = (extra_overrides or {}).get(C.CFG_EMBEDDING)
    _embed_cli = dict(_embed_cli) if isinstance(_embed_cli, Mapping) else {}

    def _embed_value(key: str, env_key: str) -> Any:
        if key in _embed_cli:            # CLI — the caller's direct value
            return _embed_cli[key]
        ov = env(env_key)                # real env > repo .env
        if ov is not None:
            return ov
        return edata[key]                # merged defaults < user JSON

    embedding = EmbeddingConfig(
        backend=str(_embed_value(C.CFG_EMBEDDING_BACKEND, ENV_EMBED_BACKEND)),
        model=str(_embed_value(C.CFG_EMBEDDING_MODEL, ENV_EMBED_MODEL)),
        ollama_url=str(_embed_value(C.CFG_OLLAMA_URL, ENV_OLLAMA_URL)),
        input_cap_chars=_int_setting(ENV_EMBED_INPUT_CAP, _embed_value(C.CFG_EMBEDDING_INPUT_CAP, ENV_EMBED_INPUT_CAP)),
        workers=_int_setting(ENV_EMBED_WORKERS, _embed_value(C.CFG_EMBEDDING_WORKERS, ENV_EMBED_WORKERS)),
    )

    # similarity (#287): the same discipline as embedding — the data
    # file is the ONLY source of defaults, presence beats truthiness,
    # CLI (the similarity block of extra_overrides) is highest.
    sdata = data.get(C.CFG_SIMILARITY)
    if not isinstance(sdata, Mapping):
        raise ConfigError(
            "config has no 'similarity' block — defaults.json is the "
            "single source of similarity defaults, and the loader refuses "
            "to reconstruct them in code"
        )
    _sim_required = (C.CFG_SIMILARITY_THRESHOLD, C.CFG_SIMILARITY_TOP_K)
    _sim_missing = [k for k in _sim_required if k not in sdata]
    if _sim_missing:
        raise ConfigError(
            f"similarity config is missing {', '.join(_sim_missing)} — "
            f"defaults.json is the single source of similarity defaults"
        )
    _sim_cli = (extra_overrides or {}).get(C.CFG_SIMILARITY)
    _sim_cli = dict(_sim_cli) if isinstance(_sim_cli, Mapping) else {}

    def _sim_value(key: str, env_key: str) -> Any:
        if key in _sim_cli:
            return _sim_cli[key]
        ov = env(env_key)
        if ov is not None:
            return ov
        return sdata[key]

    # Validated BEFORE coercion (#287 T1 review): float()/int() accept
    # exactly the malformed values these knobs must refuse — "nan" and
    # "inf" coerce cleanly, int(1.9) truncates, int(True) is 1 — and
    # T2 will let these settings drive edge reconciliation, so a bad
    # value must refuse loudly here, naming the setting.
    similarity = SimilarityConfig(
        threshold=_sim_threshold(_sim_value(
            C.CFG_SIMILARITY_THRESHOLD, ENV_SIMILARITY_THRESHOLD)),
        top_k=_sim_top_k(_sim_value(
            C.CFG_SIMILARITY_TOP_K, ENV_SIMILARITY_TOP_K)),
    )

    noise = _load_noise(data, env)
    idle_cutoff_seconds = _load_idle_cutoff(data, env)
    team = _load_team(data, env)
    auto_build = _load_auto_build(data, env)

    pricing = _load_pricing(data)
    projects, project_id_rules = _load_projects(data)

    return AnalyticsConfig(
        sources=sources,
        routing_evidence_roots=routing_evidence_roots,
        routing_calibration=calibration,
        dsn=str(resolved_dsn),
        kuzu_path=str(resolved_kuzu),
        benchmark_runs_root=runs_root,
        harness_stamps_path=harness_stamps_path,
        redaction_mode=resolved_redaction,
        judge=judge,
        embedding=embedding,
        similarity=similarity,
        team=team,
        noise=noise,
        pricing=pricing,
        auto_build=auto_build,
        idle_cutoff_seconds=idle_cutoff_seconds,
        projects=projects,
        project_id_rules=project_id_rules,
        raw=data,
        developer_id_env=env(ENV_DEVELOPER_ID),
        developer_id_cfg=_developer_id_cfg(data),
    )


def load_map(filename: str) -> dict[str, Any]:
    """Load one of the sibling config map files (file-language-map.json, …)."""
    text = resources.files(_CONFIG_PACKAGE).joinpath(filename).read_text(encoding="utf-8")
    return _load_json_text(text)
