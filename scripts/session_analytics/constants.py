# session_analytics.constants — cross-module named constants.
#
# Per the coding-standards rule: any string key that crosses a module
# boundary (copilot id, enum value, config key) is defined ONCE here and
# imported everywhere, so a rename is a single edit and a typo is an
# ImportError rather than a silent runtime mismatch.

from __future__ import annotations

# ── Copilot identifiers ────────────────────────────────────────────────
# Claude Code is the primary analyzer target; Aider is the secondary
# multi-copilot example. A generic Kiro stream-json source is registered as
# SOURCE_KIRO_STREAM_JSON below; harness-specific Kiro sources are not here.
COPILOT_CLAUDE_CODE = "claude-code"
COPILOT_AIDER = "aider"
COPILOT_PI = "pi"
#: The legacy session adapters this repository ships. A session of one with no
#: project keeps the global mode; every other source is native and is held to
#: the strictest-project rule (registry.is_legacy).
BUILTIN_LEGACY_COPILOTS = (COPILOT_CLAUDE_CODE, COPILOT_AIDER, COPILOT_PI)

# Registered record sources that yield only runs and are driven by their
# own command (with their own roots) rather than by `ingest` (#583, D22).
# Every other registered source — entry-point ones included — is listed
# by `list_adapter_ids()` and ingested. The ids are matched by name, so an
# id whose source is not registered (yet) excludes nothing.
SOURCE_AUTO_BUILD = "auto-build"
SOURCE_BENCHMARK = "benchmark"
#: The generic stream-json source (``kiro-cli chat --output-format
#: stream-json`` event files); ingested like a copilot, under a configured root.
SOURCE_KIRO_STREAM_JSON = "kiro-stream-json"
#: Each of them and the command that stores its runs, with that command's
#: own rules: `ingest` refuses to be pointed at one by name.
DEDICATED_RUN_COMMANDS: dict[str, str] = {
    SOURCE_AUTO_BUILD: "session-analytics expectations",
    SOURCE_BENCHMARK: "session-analytics correlate",
}
DEDICATED_RUN_SOURCES: tuple[str, ...] = tuple(DEDICATED_RUN_COMMANDS)

# Pi (T11.1) sources CCT's OWN emitted analytics under a project's .cct/, NOT
# Pi's native session transcript (format unverified). Defined once here.
PI_ANALYTICS_REL = ".cct/worker-analytics.jsonl"  # T7.4 interim neutral source
PI_SESSION_REL = ".cct/pi-session.json"  # T9.1 checkpoint (feature/phase)

# ── Turn roles ─────────────────────────────────────────────────────────
ROLE_USER = "user"
ROLE_ASSISTANT = "assistant"

# ── File access types ──────────────────────────────────────────────────
ACCESS_READ = "read"
ACCESS_WRITE = "write"
ACCESS_CREATE = "create"
ACCESS_DELETE = "delete"

# ── Tool-result status ─────────────────────────────────────────────────
STATUS_SUCCESS = "success"
STATUS_ERROR = "error"
STATUS_TIMEOUT = "timeout"
#: A tool that completed without reporting its outcome (is_error NULL,
#: #583 defect 2): neither success nor error is invented.
STATUS_COMPLETED = "completed"

# ── Record contract tables (#583, schema 15) ───────────────────────────
TBL_AGENT_RECORD = "agent_record"
TBL_AGENT_STEP = "agent_step"
TBL_RUN = "run"
TBL_RUN_AGENT = "run_agent"
TBL_RUN_SUBJECT = "run_subject"
TBL_RUN_EXPECTATION = "run_expectation"
TBL_OBSERVATION = "observation"
TBL_EVALUATION = "evaluation"
#: `session-analytics evaluate` (#583, FR-24): the evaluator id of the
#: failed evaluation standing for a stored record that could not be read,
#: and the `inputs_seen` key of a failed evaluation (the exception's class
#: name only: its text may carry content).
EVALUATOR_LOAD = "evaluate.load"
EVALUATE_INPUT_ERROR_TYPE = "error_type"
#: Key of the stats `evaluate_store` fills: unreadable records with no reference.
EVALUATE_UNREADABLE = "unreadable"
#: Keys of the stats `export_eventlog` fills (#583, FR-26): stored records and
#: runs that could not be read, and runs left out for naming an opted-out project.
EVENTLOG_UNREADABLE_RECORDS = "unreadable_records"
EVENTLOG_UNREADABLE_RUNS = "unreadable_runs"
EVENTLOG_LEFT_OUT_RUNS = "left_out_runs"
#: Observation names SA itself writes (FR-16, FR-17).
OBS_CHANGE_VERDICT = "change.verdict"
OBS_CHANGE_MERGED = "change.merged"
#: Attribute keys of a ``change.verdict`` observation.
OBS_ATTR_ATTEMPT_ID = "attempt_id"
OBS_ATTR_FEATURE_ID = "feature_id"
OBS_ATTR_NOTE = "note"
#: ``observation.value_type`` values: how a stored value reads back (rule 1).
OBS_VALUE_BOOL = "bool"
OBS_VALUE_INT = "int"
OBS_VALUE_FLOAT = "float"
OBS_VALUE_STR = "str"
OBS_VALUE_NULL = "null"
#: The largest magnitude of an int a DOUBLE PRECISION column holds exactly;
#: a larger int is stored in ``value_text`` with ``value_type`` ``int``.
OBS_INT_EXACT_IN_DOUBLE_MAX = 2 ** 53
#: The largest integer a BIGINT column (SQLite's INTEGER) holds; an integer a
#: source supplies beyond it is not storable and never reaches the store.
INT64_MAX = 2 ** 63 - 1
#: Capabilities fields a redacting mode makes False on the stored record
#: (redaction.capabilities_after, plan D24): ``code`` removes these ...
CAPABILITIES_REMOVED_UNDER_CODE = ("tool_input", "tool_output")
#: ... and ``metadata-only`` (or an unknown mode) these as well.
CAPABILITIES_REMOVED_UNDER_METADATA_ONLY = ("prompt", "thinking")

# ── Redaction modes ────────────────────────────────────────────────────
# ``none``          — store content verbatim.
# ``code``          — keep text previews, strip fenced code blocks + tool
#                     inputs to length + sha256 (default).
# ``metadata-only`` — store zero content; only counts/names/timestamps.
REDACT_NONE = "none"
REDACT_CODE = "code"
REDACT_METADATA_ONLY = "metadata-only"
REDACTION_MODES = (REDACT_NONE, REDACT_CODE, REDACT_METADATA_ONLY)

# ── Default multi-tenant developer id (E1) ─────────────────────────────
DEFAULT_DEVELOPER_ID = "local"

# Config key for an explicit developer id (Slice B1, #187).
CFG_DEVELOPER_ID = "developer_id"

# The CCT workflow phases — mirrors the Pi runtime's PHASE_ORDER (a
# cross-adapter shared-semantics contract item).
CCT_PHASES = ("research", "plan", "build", "review")
#: The review phase by name — referenced by phase-process metrics, which
#: must not spell it as a literal on the other side of a module boundary.
PHASE_REVIEW = "review"

#: Cap on entries returned by the settings path picker's browse
#: endpoint — a directory with 100k files must not hang the UI.
FS_BROWSE_MAX_ENTRIES = 500

#: The Pi runtime's persisted workflow state (#301). Distinct from
#: PI_SESSION_REL: that file holds only the CURRENT phase/feature, while
#: this one carries `history[]` — the timestamped, feature-bound record
#: of phases left behind, capped by the runtime at the last 50 entries.
PI_WORKFLOW_REL = ".cct/pi-workflow.json"
#: Retention cap the Pi runtime applies to `history[]` (`.slice(-50)`).
#: Surfaced in payloads so "not observed" is never read as "never
#: happened" — an eviction and an absence are different claims.
PI_WORKFLOW_HISTORY_CAP = 50

#: Adapter-neutral per-session metadata (FU-1), one row per (session, key).
TBL_SESSION_METADATA = "copilot_session_metadata"

#: `copilot_session_metadata.key` under which the Pi adapter records the
#: feature a session belongs to. Named here because it crosses a module
#: boundary — the adapter writes it, phase-process metrics read it — and a
#: literal on both sides is a silent breakage waiting to happen.
METADATA_KEY_FEATURE_ID = "feature_id"

# ── Config keys (defaults.yaml) ────────────────────────────────────────
CFG_SOURCES = "sources"
CFG_ROUTING_EVIDENCE_ROOTS = "routing_evidence_roots"
#: routing-calibration (#266): ONE nested config block; every key
#: inside is operator policy — no default value lives in Python source.
CFG_ROUTING_CALIBRATION = "routing_calibration"
CFG_SOURCE_ROOT = "root"
CFG_DSN = "dsn"
CFG_KUZU_PATH = "kuzu_path"
#: Where the benchmark harness wrote its runs (Settings → Benchmarks).
CFG_BENCHMARK_RUNS_ROOT = "benchmark_runs_root"
# ── Harness stamp (#371 A4) ────────────────────────────────────────────
# The SessionStart hook harness-stamp.sh appends one JSON line per
# session to the ledger; ingest joins it by session id. The key names
# cross the hook (bash), the reader and the store, so they live here.
# The ledger path has ONE control, CCT_HARNESS_STAMPS in the environment
# (config.ENV_HARNESS_STAMPS): the hook is bash and reads no JSON config,
# so a JSON key would move the reader and leave the writer behind.
HARNESS_STAMPS_FILENAME = "harness-stamps.jsonl"
HARNESS_KEY_SESSION_ID = "session_id"
HARNESS_KEY_RECORDED_AT = "recorded_at"
HARNESS_KEY_CLI_VERSION = "cli_version"
HARNESS_KEY_CCT_VERSION = "cct_version"
HARNESS_KEY_CCT_SHA = "cct_sha"
HARNESS_KEY_INSTRUCTIONS_DIGEST = "instructions_digest"
HARNESS_KEY_PROVIDERS_DIGEST = "providers_digest"
HARNESS_KEY_MIXED = "harness_mixed"
#: The four facts a ledger line carries (cli_version comes from the transcript).
HARNESS_LEDGER_FACTS = (
    HARNESS_KEY_CCT_VERSION, HARNESS_KEY_CCT_SHA,
    HARNESS_KEY_INSTRUCTIONS_DIGEST, HARNESS_KEY_PROVIDERS_DIGEST,
)
#: The five facts on copilot_session, in column order.
HARNESS_FACTS = (HARNESS_KEY_CLI_VERSION,) + HARNESS_LEDGER_FACTS
#: The dimensions the compare groups by and the sessions list filters on
#: (#371 A4b). A CLOSED set: the value names a column, so it never comes
#: from a caller. Order = the order the picker offers them.
HARNESS_DIMENSIONS = (
    HARNESS_KEY_INSTRUCTIONS_DIGEST, HARNESS_KEY_CCT_SHA, HARNESS_KEY_CCT_VERSION,
    HARNESS_KEY_CLI_VERSION, HARNESS_KEY_PROVIDERS_DIGEST,
)
#: The two groups that are not a dimension value: a session whose harness
#: changed mid-run, and one with no stamp at all. Both are named rows in
#: the compare and accepted by the filter, never silently dropped.
HARNESS_GROUP_MIXED = "mixed"
HARNESS_GROUP_UNSTAMPED = "unstamped"
#: Stamped, but THIS dimension was not recorded — e.g. a session that
#: carries a cli_version from its transcript while the hook had not yet
#: been installed, grouped by cct_sha. Folding these into "unstamped"
#: would claim they carry no stamp at all, which is false.
HARNESS_GROUP_ABSENT = "absent"
HARNESS_GROUPS = (HARNESS_GROUP_MIXED, HARNESS_GROUP_UNSTAMPED, HARNESS_GROUP_ABSENT)
HARNESS_VERSION_MAX_CHARS = 40
HARNESS_SHA_HEX_CHARS = 40
HARNESS_DIGEST_HEX_CHARS = 64
HARNESS_SESSION_ID_MAX_CHARS = 200
#: The Kùzu store FILE name: the packaged default under ~/.cct, and the
#: file created inside a directory when kuzu_path points at one.
KUZU_STORE_NAME = "session-analytics-graph"
CFG_REDACTION = "redaction_mode"
CFG_JUDGE = "judge"
CFG_JUDGE_DEFAULT = "default"
CFG_JUDGE_BY_COPILOT = "by_copilot"
CFG_JUDGE_BACKEND = "backend"
CFG_JUDGE_MODEL = "model"
CFG_JUDGE_WORKERS = "workers"
CFG_JUDGE_BASE_URL = "base_url"
CFG_JUDGE_API_KEY = "api_key"
CFG_OLLAMA_URL = "ollama_url"

# ── Embedding config keys (#285, E2 slice 1) ─────────────────────────
CFG_EMBEDDING = "embedding"
CFG_EMBEDDING_BACKEND = "backend"
CFG_EMBEDDING_MODEL = "model"
CFG_EMBEDDING_INPUT_CAP = "input_cap_chars"
CFG_EMBEDDING_WORKERS = "workers"

# ── Session noise config keys (#307, Studio Phase 2) ─────────────────
# Query-time exclusion of probe/temp-dir/too-short sessions from lists
# and aggregates. Keys cross config-data → config.py → session_filter.
CFG_SESSIONS = "sessions"
CFG_SESSIONS_NOISE = "noise"
CFG_NOISE_MIN_TURNS = "min_turns"
CFG_NOISE_MIN_DURATION = "min_duration_seconds"
CFG_NOISE_PATH_PATTERNS = "path_patterns"
CFG_SESSIONS_IDLE_CUTOFF = "idle_cutoff_seconds"
TBL_SESSION_ACTIVITY = "session_activity"

# ── Similarity config keys (#287, E2 slice 2) ────────────────────────
CFG_SIMILARITY = "similarity"
#: team.* — the Team tab (#174): how recent a heartbeat counts as active.
CFG_TEAM = "team"
CFG_TEAM_ACTIVE_WINDOW = "active_window_seconds"
#: team.budgets — null = no budget for that scope (Slice D of #174).
CFG_TEAM_BUDGETS = "budgets"
CFG_BUDGET_TEAM_DAILY = "team_daily_usd"
CFG_BUDGET_TEAM_MONTHLY = "team_monthly_usd"
CFG_BUDGET_DEVELOPER_DAILY = "developer_daily_usd"
CFG_BUDGET_PROJECT_DAILY = "project_daily_usd"
#: team.aliases — developer id → display name; ids sharing a name are one
#: person, folded into one row at READ time (the store keeps every id).
CFG_TEAM_ALIASES = "aliases"
#: team.runaway — what makes a still-running session a runaway.
CFG_TEAM_RUNAWAY = "runaway"
CFG_RUNAWAY_RECENT_MINUTES = "recent_minutes"
CFG_RUNAWAY_MAX_TURNS_RECENT = "max_turns_recent"
CFG_RUNAWAY_RECENT_TURNS = "recent_turns"
CFG_RUNAWAY_MAX_ERROR_SHARE = "max_error_share"
CFG_RUNAWAY_MIN_TURNS_FOR_ERROR_SHARE = "min_turns_for_error_share"
CFG_RUNAWAY_MAX_COST_RECENT = "max_cost_recent_usd"
#: Alert levels: a warning is worth a look, a breach is the bound crossed.
ALERT_WARNING = "warning"
ALERT_BREACH = "breach"
ALERT_LEVELS = (ALERT_WARNING, ALERT_BREACH)
#: A budget alert starts warning at this share of the budget, and at this
#: share of an auto-build run's cost or wall-clock cap.
BUDGET_WARNING_SHARE = 0.8
#: The auto-build block of the alerts report (auto-build-cap-alerts): was
#: the ledger root read at all, and how many runs were still running.
ALERT_AUTO_BUILD = "auto_build"
ALERT_AUTO_BUILD_EVALUATED = "evaluated"
ALERT_AUTO_BUILD_LIVE_RUNS = "live_runs"

# ── Auto-build runs (#190 §12, auto-build-run-surface) ──────────────────
#: auto_build.* — where the auto-build driver's ledgers are read from and
#: how recent a state.json write still counts as a live run.
CFG_AUTO_BUILD = "auto_build"
CFG_AUTO_BUILD_LEDGER_ROOT = "ledger_root"
CFG_AUTO_BUILD_ACTIVE_WINDOW = "active_window_seconds"
#: The two directories read beneath the ledger root: the driver writes
#: the first (CCT_AUTOBUILD_DIR's default); a person moves finished
#: ledgers into the second by hand.
AUTO_BUILD_LIVE_DIR = "auto-build"
AUTO_BUILD_ARCHIVE_DIR = "auto-build-archive"
AUTO_BUILD_SUBDIRS = (AUTO_BUILD_LIVE_DIR, AUTO_BUILD_ARCHIVE_DIR)
#: Ledger files the reader knows (scripts/auto-build-loop.sh writes them).
LEDGER_STATE_FILE = "state.json"
LEDGER_EVENTS_FILE = "events.jsonl"
LEDGER_TERMINATION_FILE = "termination.json"
LEDGER_TRIAGE_FILE = "triage-report.md"
LEDGER_ESCALATIONS_DIR = "escalations"
LEDGER_VERIFICATION_FILE = "verification-results.json"
LEDGER_PHASE_DIR_PREFIX = "phase-"
LEDGER_REVIEW_DIR = "review"
LEDGER_REVIEW_SUMMARY = f"{LEDGER_REVIEW_DIR}/loop-summary.json"
#: #415 — the build session's result file(s) in a phase directory. The
#: driver writes build-result-1.json and, after a max-turns continuation,
#: build-result-2.json; the launcher's JSON result carries `session_id`.
LEDGER_BUILD_RESULT_GLOB = "build-result-*.json"
#: Copilots an unrouted auto-build session can have run under, in lookup
#: order. An unrouted run's ledger does not record the backend
#: (CCT_AUTOBUILD_BACKEND is an env var), so its native id is matched
#: with each in turn. A routed run records its backend in state.json
#: under ``routing_identity``; the lookup uses that copilot only, and
#: none for codex, which the store does not ingest.
RUN_SESSION_COPILOTS = (COPILOT_CLAUDE_CODE, COPILOT_PI)
STATE_ROUTING_IDENTITY_KEY = "routing_identity"
ROUTING_IDENTITY_BACKEND_KEY = "backend"
RUN_BACKEND_COPILOTS = {"claude": COPILOT_CLAUDE_CODE, "pi": COPILOT_PI}
#: codex writes its raw event stream to the result file; the driver's
#: codex_result_obj takes the session id from the last of these events.
CODEX_THREAD_STARTED_EVENT = "thread.started"
CODEX_THREAD_ID_KEY = "thread_id"
#: The reviewer readiness probe the driver runs in preflight (#334).
LEDGER_PROBE_FILE = "reviewer-probe.json"
#: A termination the driver kept under a dated name because the run was
#: resumed or terminated a second time (#190 D2): termination-<epoch>.json.
#: The globs below are prefilters only — the epoch and the round number
#: are what identify the file, so a reader must still parse them.
LEDGER_KEPT_TERMINATION_PREFIX = "termination-"
LEDGER_KEPT_TERMINATION_GLOB = f"{LEDGER_KEPT_TERMINATION_PREFIX}[0-9]*.json"
#: One review round's findings, written by scripts/review-round-runner.sh.
LEDGER_FINDINGS_PREFIX = "findings-round-"
LEDGER_FINDINGS_GLOB = f"{LEDGER_FINDINGS_PREFIX}[0-9]*.json"
#: Ledger states after which the driver writes nothing more.
LEDGER_TERMINAL_STATUSES = frozenset({"done", "terminated_policy", "parked", "aborted"})
#: Journal events that are policy decisions — what the driver DECIDED,
#: as opposed to progress (status, phase_commit, pushed …).
POLICY_EVENTS = frozenset({
    "terminated_policy", "parked", "review_state_reset", "review_bypass_accepted", "reviewer_fallback",
    "worktree_left_dirty", "termination_kept",
    "artifact_skipped", "artifact_error", "merge_skipped", "merge_armed",
    "merge_already_armed", "cap_updated", "capability_downgrade", "visual_waiver",
    "coverage_gate", "verifier_gate", "advisory_skipped", "cost_debit_failed",
    "max_turns_continuation", "wip_push_failed", "notify_failed",
})

# ── The review view of one run (#532, ide-review-view) ──────────────────
#: auto_build.evidence_max_bytes: the most text one evidence request returns.
CFG_AUTO_BUILD_EVIDENCE_MAX_BYTES = "evidence_max_bytes"
#: The closed list of evidence files (config_data/run-evidence.json).
RUN_EVIDENCE_SPEC_FILE = "run-evidence.json"
#: The seven states of a gate (FR-3).
GATE_PASSED = "passed"
GATE_FAILED = "failed"
GATE_PARKED = "parked"
GATE_BYPASSED = "bypassed"
GATE_INCONCLUSIVE = "inconclusive"
GATE_MISSING = "missing"
GATE_STALE = "stale"
GATE_STATES = (GATE_PASSED, GATE_FAILED, GATE_PARKED, GATE_BYPASSED, GATE_INCONCLUSIVE, GATE_MISSING, GATE_STALE)
#: The states FR-5 rule 2 turns stale: those that stand on recorded evidence.
GATE_STALEABLE = frozenset({GATE_PASSED, GATE_FAILED, GATE_BYPASSED, GATE_INCONCLUSIVE})
#: Gate kinds; a gate id is phase-<n>/<kind>, run/verifier/<FR> or run/landing-tests.
GATE_KIND_TESTS = "tests"
GATE_KIND_TASKS = "tasks"
GATE_KIND_REVIEW = "review"
GATE_KIND_VERIFIER = "verifier"
GATE_KIND_LANDING = "landing-tests"
GATE_RUN_PREFIX = "run"
#: The escalation reason that parks each gate (scripts/auto-build-loop.sh).
GATE_STOP_REASONS = {
    GATE_KIND_TESTS: "test_failure",
    GATE_KIND_TASKS: "incomplete_phase",
    GATE_KIND_REVIEW: "review_breaker",
    GATE_KIND_LANDING: "test_failure",
}
#: A test_failure escalation whose history carries this key is the landing tests'.
ESC_HISTORY_LANDING_RC_KEY = "landing_rc"
#: The phase's task_check word → its gate state (spec decision 7).
TASK_CHECK_STATES = {
    "passed": GATE_PASSED,
    "noted": GATE_FAILED,
    "skipped": GATE_INCONCLUSIVE,
    "owner_resolved": GATE_BYPASSED,
}
TASK_CHECK_PASSED = "passed"
TASK_CHECK_OWNER_RESOLVED = "owner_resolved"
REVIEW_VERDICT_PASS = "PASS"
REVIEW_VERDICT_FAIL = "FAIL"
#: What a phase accepted on a human bypass says in place of a reviewer verdict (FR-4).
REVIEW_VERDICT_BYPASSED = "bypassed"
STATE_BYPASS_APPROVED_KEY = "bypass_approved"
SUMMARY_BYPASS_KEY = "bypass"
#: The ledger events the review view reads.
LEDGER_EVENT_RESUMED = "resumed"
LEDGER_EVENT_PHASE_TESTS = "phase_tests"
LEDGER_EVENT_LANDING_TESTS = "landing_tests"
LEDGER_EVENT_REVIEW_PASS = "review_pass"
LEDGER_EVENT_REVIEW_BYPASS = "review_bypass_accepted"
LEDGER_EVENT_TASK_CHECKS = frozenset({"task_check_passed", "task_check_noted", "task_check_skipped"})
LEDGER_EVENT_MILESTONE = "milestone"
#: Checkpoint ids (FR-2, FR-6).
CHECKPOINT_START = "start"
CHECKPOINT_RESUME_PREFIX = "resume-"
#: Run statuses that put a decision before a person (FR-9).
STATUS_PARKED = "parked"
STATUS_MILESTONE_PAUSED = "milestone-paused"
STATUS_TERMINATED = "terminated_policy"
DECISION_PARKED = "parked"
DECISION_MILESTONE = "milestone"
DECISION_TERMINATED = "terminated"
#: The /review-decide choices for an open review_breaker.
REVIEW_DECIDE_CHOICES = ("approve", "reject", "retry")
REVIEW_DECIDE_COMMAND = "/review-decide"
#: The milestone sign-off line the driver asks for (milestone_pause).
MILESTONE_SIGNOFF_LINE = "approved-by: <name> <date>"
RESUME_COMMAND_TEMPLATE = "scripts/auto-build-loop.sh {feature_id} --resume"
#: The subject tag of every driver commit (FR-5 rule 2).
AUTO_BUILD_COMMIT_TAG = "[auto-build]"
#: Seconds one read-only git command may take.
REVIEW_GIT_TIMEOUT_SEC = 10
#: Values from a ledger reach git or a path only when they match these.
FEATURE_ID_PATTERN = r"^[A-Za-z0-9][A-Za-z0-9._-]*$"
GIT_COMMIT_ID_PATTERN = r"^[0-9a-f]{7,40}$"
EVIDENCE_NAME_PATTERN = r"^[A-Za-z0-9._-]+$"
#: A state.json phase key reaches a path only when it is ASCII digits,
#: applied with re.fullmatch (\d and int() also take other digits).
PHASE_KEY_PATTERN = r"[0-9]+"
#: The state.json schema versions the review view knows (FR-10).
STATE_SCHEMA_VERSION_KEY = "schema_version"
STATE_SCHEMA_VERSIONS_KNOWN = (1,)
#: An evidence id is <area>--<relative path with / written as -->.
EVIDENCE_ID_SEPARATOR = "--"
EVIDENCE_AREA_SPEC = "spec"
EVIDENCE_AREA_LEDGER = "ledger"
SPECS_DIR = "specs"
SPEC_SUMMARY_FILE = "automation-summary.md"
LEDGER_RUN_REPORT_FILE = "run-report.md"
LEDGER_LANDING_LOG_FILE = "landing-test.log"
#: The kept /review-decide decision of an escalation (consume_review_decision).
LEDGER_DECISION_FILE_PREFIX = "decision-"
#: The profile whose task gaps and review findings are noted and do not stop a run.
PROFILE_ADVISORY = "advisory"
#: How a finding with no recorded disposition is counted (FR-8).
FINDING_OPEN_DISPOSITION = "open"
#: The Studio page of one run (FR-2, FR-11).
REVIEW_PAGE_PREFIX = "/runs/"
#: The driver's event details name their phase as "phase <n> …" and a
#: test exit code as "rc=<n>".
LEDGER_EVENT_PHASE_PATTERN = r"^phase (\d+)\b"
LEDGER_EVENT_RC_PATTERN = r"\brc=(-?\d+)\b"

# ── Completion claims (#649): did a phase that reported done hold up? ────
#: What a check says about a phase's hand-off. A record that is missing,
#: unreadable or older than the check is unknown, never held.
CLAIM_HELD = "held"
CLAIM_CONTRADICTED = "contradicted"
CLAIM_UNKNOWN = "unknown"
CLAIM_WORDS = (CLAIM_CONTRADICTED, CLAIM_HELD, CLAIM_UNKNOWN)
#: The state of a phase: held and contradicted as above, or one of these.
CLAIM_NO_HAND_OFF = "no_hand_off"
CLAIM_DECLARED_INCOMPLETE = "declared_incomplete"
CLAIM_UNDETERMINED = "undetermined"
#: The states of a phase that reported done; the first two make the rate.
CLAIM_REPORTED_DONE_STATES = (CLAIM_CONTRADICTED, CLAIM_HELD, CLAIM_UNDETERMINED)
CLAIM_STATES = (CLAIM_NO_HAND_OFF, CLAIM_DECLARED_INCOMPLETE, *CLAIM_REPORTED_DONE_STATES)
#: The three checks. The first review round is shown beside the rate, not in it.
CLAIM_CHECK_TESTS = "tests"
CLAIM_CHECK_TASKS = "tasks"
CLAIM_CHECK_REVIEW = "review_first_round"
CLAIM_CHECKS = (CLAIM_CHECK_TESTS, CLAIM_CHECK_TASKS, CLAIM_CHECK_REVIEW)
#: The phase_tests event of a build session's own work, before any fix
#: session. The exit code is missing from the match when it is not a number.
#: Not anchored at the end: the log path follows the code in the detail.
LEDGER_EVENT_FIRST_ATTEMPT_PATTERN = r"^phase [0-9]+ attempt 1 rc=(?:(-?[0-9]+)(?!\S))?"
LEDGER_FIRST_FINDINGS = f"{LEDGER_REVIEW_DIR}/{LEDGER_FINDINGS_PREFIX}1.json"
#: The stop after which a resumed run starts the phase's review loop again at round 1.
STOP_REASON_REVIEW_INCONCLUSIVE = "review_inconclusive"
#: The human verdict on the PR a run produced (#190 §12). Absence = no
#: verdict yet; nothing derives one.
VERDICT_MERGED_UNMODIFIED = "merged_unmodified"
VERDICT_MERGED_WITH_FIXES = "merged_with_fixes"
VERDICT_REJECTED = "rejected"
VERDICTS = (VERDICT_MERGED_UNMODIFIED, VERDICT_MERGED_WITH_FIXES, VERDICT_REJECTED)
VERDICT_NOTE_MAX_CHARS = 2000
CFG_SIMILARITY_THRESHOLD = "threshold"
CFG_SIMILARITY_TOP_K = "top_k"

# ── Per-project privacy config keys (session-analytics-privacy-granularity) ──
CFG_PROJECTS = "projects"
CFG_PROJECT_INGEST = "ingest"
CFG_PROJECT_IDS = "project_ids"
CFG_PROJECT_ID_MATCH = "match"
CFG_PROJECT_ID_ID = "id"
INGEST_ON = "on"
INGEST_OFF = "off"
INGEST_MODES = (INGEST_ON, INGEST_OFF)

# ── Pricing config keys (E5 cost tracking) ─────────────────────────────
# Rates are per-1,000,000 tokens. Each model entry declares its own
# ``currency`` + ``effective_date`` (the "version" stamped onto priced
# turns via ``copilot_turn.cost_price_version``).
CFG_PRICING = "pricing"
CFG_PRICING_MODELS = "models"
CFG_PRICE_CURRENCY = "currency"
CFG_PRICE_EFFECTIVE_DATE = "effective_date"
CFG_PRICE_INPUT = "input"
CFG_PRICE_OUTPUT = "output"
CFG_PRICE_CACHE_READ = "cache_read"
CFG_PRICE_CACHE_WRITE = "cache_write"

# ── Stable CLI exit codes (mirror benchmark_runner) ────────────────────
EXIT_OK = 0
EXIT_USAGE = 2
EXIT_RUNTIME = 3
EXIT_NOT_IMPLEMENTED = 8

# ── Content-preview length (chars) for content_preview columns ─────────
CONTENT_PREVIEW_CHARS = 500
INPUT_PREVIEW_CHARS = 500

# ── Export command (E7 CSV/Parquet export, issue #87) ──────────────────
EXPORT_FORMAT_CSV = "csv"
EXPORT_FORMAT_PARQUET = "parquet"
EXPORT_FORMAT_HTML = "html"  # one Studio view as a page (#571), not a table
EXPORT_FORMATS = (EXPORT_FORMAT_CSV, EXPORT_FORMAT_PARQUET, EXPORT_FORMAT_HTML)
SNAPSHOT_SESSIONS = "sessions"
SNAPSHOT_RUNS = "runs"
SNAPSHOT_ROUTING = "routing"
SNAPSHOT_BENCHMARK = "benchmark"
SNAPSHOT_VIEWS = (SNAPSHOT_SESSIONS, SNAPSHOT_RUNS, SNAPSHOT_ROUTING, SNAPSHOT_BENCHMARK)

EXPORT_TABLE_SESSIONS = "sessions"
EXPORT_TABLE_TURNS = "turns"
EXPORT_TABLE_LABELS = "labels"
EXPORT_TABLE_KPIS = "kpis"
EXPORT_TABLE_BENCHMARK_RESULTS = "benchmark_results"  # E9 outcomes (#92)
EXPORT_TABLE_TRACE_DOCUMENTS = "trace_documents"      # E10 Slice A (#98)
EXPORT_TABLE_FEEDBACK = "feedback"                    # #371 A3
EXPORT_TABLE_ALL = "all"
# The actual queryable tables (i.e. everything except the "all" pseudo-table).
EXPORT_DATA_TABLES = (
    EXPORT_TABLE_SESSIONS, EXPORT_TABLE_TURNS, EXPORT_TABLE_LABELS, EXPORT_TABLE_KPIS,
    EXPORT_TABLE_BENCHMARK_RESULTS, EXPORT_TABLE_TRACE_DOCUMENTS, EXPORT_TABLE_FEEDBACK,
)
EXPORT_TABLES = EXPORT_DATA_TABLES + (EXPORT_TABLE_ALL,)

# ── Benchmark ↔ session correlation (E9, issue #91) ────────────────────
# The ``copilot_session`` column stamped by ``correlate.py`` with a linked
# benchmark run's attempt directory (NULL for organic sessions). Crosses the
# store/export/dashboard/correlate module boundary, so it lives here once.
COL_BENCHMARK_RUN_DIR = "benchmark_run_dir"

# The benchmark harness's per-attempt artifact filename (``run.py``) and the
# JSON key-path, inside that file, to the Claude Code session id
# (``run_record["backend"]["metadata"]["session_id"]`` — may be null/absent
# for bare mode, timeouts, or non-claude backends).
RUN_RECORD_FILENAME = "run-record.json"
RUN_RECORD_SESSION_ID_PATH = ("backend", "metadata", "session_id")
# Required top-level backend id in every run-record (schema: backend_id). The
# claude-code backend writes the same string as COPILOT_CLAUDE_CODE, so the
# CLI scopes the link to records whose backend_id matches that constant.
RUN_RECORD_BACKEND_ID_KEY = "backend_id"
# #574: a capped/failed refresh run is marked partial by writing this file
# at its run directory root; correlate skips every run record beneath it.
PARTIAL_MARKER_FILENAME = "partial.json"

# ── Benchmark outcomes (E9 outcome slice, issue #92) ───────────────────
# score.json sits next to run-record.json in each attempt dir (writer:
# scripts/benchmark_runner/run.py; schema: benchmarks/schema/score.schema.json).
SCORE_FILENAME = "score.json"
# The classifier's closed result vocabulary — a value outside this set is a
# MALFORMED score (strict-reject, D-parse-strictness), not a new category.
SCORE_RESULTS = ("pass", "fail", "error", "timeout")
TBL_BENCHMARK_RESULT = "benchmark_result"
#: Per-turn judge labels (E10 label correlation reads them alongside
#: archived traces, so the table name crosses a module boundary).
TBL_HEURISTIC_LABEL = "heuristic_label"

# Session-level LLM analysis (#65 Phase 1). The kind names cross the
# config-data / API / Studio boundary, so they live here.
TBL_SESSION_ANALYSIS = "session_analysis"
#: #515: the loosest mode of the session text each stored analysis's judge
#: was sent, one row per (session_ref, kind). An analysis with no row was
#: stored before schema 14 and counts as `none`.
TBL_SESSION_ANALYSIS_MODE = "session_analysis_mode"
ANALYSIS_KIND_TUNING = "tuning"
ANALYSIS_KIND_COACHING = "coaching"
ANALYSIS_KIND_EFFICIENCY = "efficiency"
ANALYSIS_KINDS = (ANALYSIS_KIND_TUNING, ANALYSIS_KIND_COACHING, ANALYSIS_KIND_EFFICIENCY)
#: What the judge saw: archived full text, content previews only, or both.
TRANSCRIPT_SOURCE_ARCHIVE = "archive"
TRANSCRIPT_SOURCE_PREVIEW = "preview"
TRANSCRIPT_SOURCE_MIXED = "mixed"
#: Analysis parse statuses beyond the judge's own sentinels.
ANALYSIS_PARSE_MISSING_KEYS = "missing_keys"
#: The model answered but hit its output cap before closing the document.
ANALYSIS_PARSE_ANSWER_TRUNCATED = "answer_truncated"

# Judge validation (#313). A "label source" names where labels come
# from: `rubric:<rubric_name>` (a judge run) or `human:<labeler>`; a bare
# name means a rubric. The prefixes cross CLI / API / Studio.
TBL_HUMAN_LABEL = "human_label"
#: The two completion-claim labels (#649), from the judge and from a person.
#: Tables of their own: a column on heuristic_label or human_label would
#: force a store recreate, which deletes what a person typed.
TBL_HEURISTIC_CLAIM_LABEL = "heuristic_claim_label"
TBL_HUMAN_CLAIM_LABEL = "human_claim_label"
LABEL_FOLLOWS_CLAIM = "follows_completion_claim"
LABEL_CLAIM_CONTRADICTED = "completion_claim_contradicted"

# Session tags (Studio): the two a person sets by hand. "analyzed" is
# derived from session_analysis and is never stored as a flag.
TBL_SESSION_FLAG = "session_flag"
TBL_LOCAL_HEARTBEAT = "local_heartbeat"
FLAG_FAVORITE = "favorite"
FLAG_TODO = "todo"
SESSION_FLAGS = (FLAG_FAVORITE, FLAG_TODO)
LABEL_SOURCE_RUBRIC = "rubric"
#: The packaged rubric's boolean labels, by column name on heuristic_label
#: (and human_label). One list: export orders its columns by it, and the
#: sessions list's ``label`` filter (#371 A2) accepts exactly these.
LABEL_BOOL_NAMES = (
    "user_corrects_agent", "user_asks_question", "user_gives_command",
    "agent_asks_clarification", "user_changes_approach",
    "agent_changes_approach", "has_misunderstanding", "response_helpful",
    "rework_detected",
)
LABEL_SOURCE_HUMAN = "human"
#: The metric names of a heuristic label read as an Evaluation: the nine
#: booleans (LABEL_BOOL_NAMES), then these two.
LABEL_METRIC_SENTIMENT = "sentiment"
LABEL_METRIC_QUALITY = "interaction_quality"
#: Stand-in for a judge id or prompt version a stored row does not name.
JUDGE_UNKNOWN = "unknown"
JUDGE_EVALUATOR_PREFIX = "judge:"
#: `inputs_seen` keys of a session analysis read as an Evaluation.
JUDGE_INPUT_TRANSCRIPT_SOURCE = "transcript_source"
JUDGE_INPUT_TRANSCRIPT_CHARS = "transcript_chars"
JUDGE_INPUT_TRUNCATED = "truncated"
JUDGE_INPUT_MODE = "mode"
#: `inputs_seen` key of a label whose turn has no step to target: the turn's
#: sequence number, the label then targeting the agent_record.
JUDGE_INPUT_TURN_SEQ = "turn_seq"

# ── Expectations (#371 A5) ─────────────────────────────────────────────
# What an unattended auto-build run was required to achieve, and how it
# came out. Every name here crosses the ledger reader, the store and the
# API, so it lives in one place.
#
# Stored as Runs (#583, FR-18): `run` / `run_expectation` / `observation` /
# `run_agent` hold what the four `expectation_*` tables held, and the names
# below are how the auto-build source maps a ledger onto them (plan D19).
RUN_WORKFLOW_AUTO_BUILD = "auto-build"
SUBJECT_TASK = "task"
EXPECTATION_SOURCE_SPEC = "spec"
#: A verifier result is an observation named `verifier.<kind>`.
OBS_VERIFIER_PREFIX = "verifier."
#: Attributes of an auto-build Run.
AB_ATTR_FEATURE_ID = "feature_id"
AB_ATTR_ATTEMPT_ID = "attempt_id"
AB_ATTR_STATUS = "status"
AB_ATTR_RUN_FINGERPRINT = "run_fingerprint"
AB_ATTR_CONTRACT_FINGERPRINT = "contract_fingerprint"
AB_ATTR_BRANCH_BASE_REF = "branch_base_ref"
AB_ATTR_LEDGER_PATH = "ledger_path"
AB_ATTR_LEDGER_ROOT = "ledger_root"
AB_ATTR_EVALUATED_AT = "evaluated_at"
#: Attributes of a verifier-result observation.
AB_OBS_ATTR_ORDINAL = "ordinal"
AB_OBS_ATTR_VERIFIER = "verifier"
#: The attribute keys that, when an observation a run carries has them, are
#: part of its identity across a re-store (``runs.upsert_run``): the row keeps
#: its id, and so the feedback on it, only while target, name, expectation id
#: and these values match. A source whose observations share a name and an
#: expectation should put what tells them apart in one of these attributes.
#: Auto-build: the verifier's own command or name. Benchmark facts differ by
#: name already and need none.
CARRIED_IDENTITY_ATTRIBUTES = (AB_OBS_ATTR_VERIFIER,)
AB_OBS_ATTR_WAIVED = "waived"
AB_OBS_ATTR_DETAIL = "detail"
AB_OBS_ATTR_EVIDENCE = "evidence"
# A benchmark attempt as a Run (#583, FR-19, plan Phase 7). The run record and
# its score.json are mapped onto the run tables by sources/benchmark.py; the
# `benchmark_result` row stays the projection the dashboard, predict and the
# export read.
RUN_WORKFLOW_BENCHMARK = "benchmark"
RUN_JOB_TYPE_BENCHMARK = "benchmark"
SUBJECT_BENCHMARK_TASK = "benchmark_task"
#: Observation names of a benchmark Run: one per score fact present.
OBS_CHECK_TESTS = "check.tests"
OBS_CHECK_LINT = "check.lint"
OBS_CHECK_TYPECHECK = "check.typecheck"
OBS_BENCHMARK_ELAPSED = "benchmark.elapsed_seconds"
OBS_CHANGE_FILES_CHANGED = "change.files_changed"
OBS_CHANGE_LINES_ADDED = "change.lines_added"
OBS_CHANGE_LINES_REMOVED = "change.lines_removed"
#: Attributes of a benchmark Run.
BM_ATTR_RUN_ID = "run_id"
BM_ATTR_ATTEMPT = "attempt"

#: The artifact kind of a verifier's log.
ARTIFACT_KIND_LOG = "log"
#: The `RecordRef.metadata` key carrying the ledger's subdirectory.
REF_META_LEDGER_ROOT = "ledger_root"
#: Longest log path kept from a ledger.
EXPECTATION_LOG_PATH_MAX_CHARS = 1000

#: The three-state normalization of a verifier outcome. `unknown` is
#: "the outcome establishes neither answer" — a waived entry, a bound
#: that was hit, a run that could not be bounded, a visual `unreached`.
EXPECTATION_MET = "met"
EXPECTATION_NOT_MET = "not_met"
EXPECTATION_UNKNOWN = "unknown"
EXPECTATION_STATES = (EXPECTATION_MET, EXPECTATION_NOT_MET, EXPECTATION_UNKNOWN)
#: An expectation with no result row: no recoverable consolidated
#: result. NOT a stored state — the absence of rows is the fact.
EXPECTATION_UNEVALUATED = "unevaluated"

#: Whether the admitted requirement text could be recovered from
#: spec.md at the run's branch_base_ref and hash-verified.
STATEMENT_SOURCE_RECOVERED = "recovered"
STATEMENT_SOURCE_UNAVAILABLE = "unavailable"
STATEMENT_SOURCES = (STATEMENT_SOURCE_RECOVERED, STATEMENT_SOURCE_UNAVAILABLE)

#: The driver's verifier kinds (shared/schemas/verification.schema.json).
VERIFIER_KIND_DETERMINISTIC = "deterministic"
VERIFIER_KIND_CONFORMANCE = "runtime_conformance"
VERIFIER_KIND_VISUAL = "visual"
VERIFIER_KINDS = (
    VERIFIER_KIND_DETERMINISTIC, VERIFIER_KIND_CONFORMANCE, VERIFIER_KIND_VISUAL,
)
#: The visual harness's verdicts; `skip` is green only under a frozen
#: waiver and `unreached` is always red (auto-build-loop.sh).
VISUAL_VERDICT_UNREACHED = "unreached"
#: Ledger files A5 reads that have no constant yet.
LEDGER_FROZEN_CONTRACT_FILE = "frozen-contract.json"
LEDGER_EVENT_INIT = "init"
LEDGER_EVENT_VERIFIER_GATE = "verifier_gate"
#: Bounds on the text A5 copies out of a ledger so it survives pruning.
EXPECTATION_STATEMENT_MAX_CHARS = 4000
EXPECTATION_DETAIL_MAX_CHARS = 4000
EXPECTATION_EVIDENCE_MAX_CHARS = 8000
EXPECTATION_VERIFIER_MAX_CHARS = 2000

# ── Session threads (#371 A6) ──────────────────────────────────────────
# Which session was resumed from which, proven by identifiers the
# transcript exposes natively. Every name here crosses the detection
# pass, the store, the API and the Studio, so it lives in one place.
TBL_SESSION_THREAD = "session_thread"
TBL_THREAD_MEMBER = "thread_member"
TBL_THREAD_EDGE = "thread_edge"
TBL_THREAD_RELATION_CANDIDATE = "thread_relation_candidate"

#: A thread is `active`, or `redirected` at the thread that survived a
#: connection. Both thread_ids stay valid and immutable: a lookup by a
#: redirected id resolves to its survivor rather than failing.
THREAD_STATUS_ACTIVE = "active"
THREAD_STATUS_REDIRECTED = "redirected"
THREAD_STATUSES = (THREAD_STATUS_ACTIVE, THREAD_STATUS_REDIRECTED)

#: How a candidate pair was FOUND. Neither value authorizes an edge:
#: adapter grouping proves common membership, not predecessor order, so
#: direction always comes from the containment rule below.
THREAD_PROVENANCE_NATIVE_GROUP = "native_group"
THREAD_PROVENANCE_UUID_CONTAINMENT = "uuid_containment"
THREAD_PROVENANCES = (
    THREAD_PROVENANCE_NATIVE_GROUP, THREAD_PROVENANCE_UUID_CONTAINMENT,
)
#: Deterministic precedence when one pair arrives from BOTH discovery
#: paths: `native_group` wins, because it is the stronger statement
#: about how the pair was found (the adapter grouped the two
#: transcripts) and because "whichever arrived first" would make the
#: stored provenance depend on iteration order.
THREAD_PROVENANCE_PRECEDENCE = (
    THREAD_PROVENANCE_NATIVE_GROUP, THREAD_PROVENANCE_UUID_CONTAINMENT,
)

#: Whether a source can express lineage at all. DERIVED from adapter
#: capability, never stored and never inferred from whether a link was
#: found: a claude-code session with no thread is "no ancestor found",
#: an aider or pi session is "cannot express lineage", and the two must
#: not render alike.
LINEAGE_SUPPORT_NATIVE = "native"
LINEAGE_SUPPORT_UNSUPPORTED = "unsupported"
LINEAGE_SUPPORTS = (LINEAGE_SUPPORT_NATIVE, LINEAGE_SUPPORT_UNSUPPORTED)

#: The ancestry rule, VERSIONED. Containment is only the GATE; direction
#: comes from net growth:
#:
#:   1. gate      s = |A ∩ B| >= THREAD_MIN_SHARED_UUIDS
#:                and max(s/|A|, s/|B|) >= THREAD_CONTAINMENT_THRESHOLD
#:   2. differences   a_only = |A \ B|, b_only = |B \ A|
#:   3. direction b_only > a_only -> A is ancestor of B
#:                a_only > b_only -> B is ancestor of A
#:                equal           -> NO EDGE, an unresolved candidate
#:
#: A symmetric ratio comparison cannot express the real data and was
#: never shipped. Measured over the one lineage in the corpus — in the
#: SAME universe the turn-uuid index holds, i.e. records the adapter
#: admits as turns, sizes 8/61/487/517 — the deepest real link
#: (`7751a598` -> `0e451eb6`, 464 shared) has containment 0.953 forward
#: and 0.897 REVERSE, so a symmetric rule calls it a duplicate; and no
#: threshold repairs that, because raising it above 0.897 destroys the
#: `ad35b1c9` edges at 0.750. Net growth decides it correctly and for
#: the right reason: a resume after a compaction drops some turns and
#: adds more — that link trimmed 23 and added 53, so `0e451eb6` is the
#: descendant.
#:
#: The floor stops a single coincidentally shared uuid from inventing a
#: thread; the smallest real edge observed shares 6.
#:
#: The version is stamped on every edge and candidate so a later change
#: to the rule stays distinguishable from a change in the data. Bump it
#: whenever the gate, the direction test or either bound moves.
THREAD_CONTAINMENT_THRESHOLD = 0.5
THREAD_MIN_SHARED_UUIDS = 2
THREAD_RULE_VERSION = "containment-net-growth-v1"

#: Why a gated pair produced no edge. The two are NOT the same problem
#: and must not render alike: one says the sources are
#: indistinguishable, the other says they DIFFER and the rule cannot say
#: which came first — which is why the record is a relation candidate
#: and not a merge candidate. Merging a `direction_ambiguous` pair would
#: destroy real information.
#: `a_only == b_only == 0` — the two carry identical uuid sets.
CANDIDATE_DUPLICATE_IDENTITY = "duplicate_identity"
#: `a_only == b_only > 0` — each side has as much the other lacks, so
#: neither grew. Not necessarily something that should be merged.
CANDIDATE_DIRECTION_AMBIGUOUS = "direction_ambiguous"
CANDIDATE_KINDS = (CANDIDATE_DUPLICATE_IDENTITY, CANDIDATE_DIRECTION_AMBIGUOUS)

# ── Feedback (#371 A3) ─────────────────────────────────────────────────
# A named, typed judgement on a session, a turn or a tool call. The
# source types cross store / API / Studio; the vocabulary is the list the
# control offers and the server types by. A name outside it is a custom
# name (any one supported type, non-blank, bounded).
TBL_FEEDBACK = "feedback"
FEEDBACK_SOURCE_HUMAN = "human"
FEEDBACK_SOURCE_JUDGE = "judge"
FEEDBACK_SOURCE_CODE = "code"
FEEDBACK_SOURCE_TYPES = (FEEDBACK_SOURCE_HUMAN, FEEDBACK_SOURCE_JUDGE, FEEDBACK_SOURCE_CODE)
FEEDBACK_TYPE_BOOL = "bool"
FEEDBACK_TYPE_NUM = "num"
FEEDBACK_TYPE_TEXT = "text"
FEEDBACK_NAME_RATING = "rating"
FEEDBACK_NAME_NOTE = "note"
FEEDBACK_RATING_MIN = 1
FEEDBACK_RATING_MAX = 5
#: name → required value type, in the order the control offers them:
#: the nine rubric booleans, then rating, then note.
FEEDBACK_VOCABULARY = tuple(
    [(n, FEEDBACK_TYPE_BOOL) for n in LABEL_BOOL_NAMES]
    + [(FEEDBACK_NAME_RATING, FEEDBACK_TYPE_NUM), (FEEDBACK_NAME_NOTE, FEEDBACK_TYPE_TEXT)]
)
FEEDBACK_NAME_MAX_CHARS = 80
FEEDBACK_TEXT_MAX_CHARS = 4000
FEEDBACK_RATIONALE_MAX_CHARS = 4000
FEEDBACK_SOURCE_ID_MAX_CHARS = 120
# score.json field keys. These cross the benchmark_runner → session_analytics
# boundary (run.py writes them; correlate.py reads them), so per the repo's
# constants rule they live here once — same treatment as RUN_RECORD_* above.
SCORE_KEY_BENCHMARK_ID = "benchmark_id"
SCORE_KEY_TASK_ID = "task_id"
SCORE_KEY_RUN_ID = "run_id"
SCORE_KEY_ATTEMPT = "attempt"
SCORE_KEY_RESULT = "result"
SCORE_KEY_SCORES = "scores"
SCORE_KEY_DERIVED = "derived"
SCORE_KEY_TESTS_PASSED = "tests_passed"
SCORE_KEY_LINT_PASSED = "lint_passed"
SCORE_KEY_TYPECHECK_PASSED = "typecheck_passed"
SCORE_KEY_ELAPSED_SECONDS = "elapsed_seconds"
SCORE_KEY_FILES_CHANGED = "files_changed"
SCORE_KEY_LINES_ADDED = "lines_added"
SCORE_KEY_LINES_REMOVED = "lines_removed"

# ── Trace archive (E10 Slice A, issue #98) ─────────────────────────────
# Durable, redaction-safe full-text trace retention. Explicit per-project
# opt-in only: `projects.<key>.trace_archive: true` (OFF by default).
TBL_TRACE_DOCUMENT = "trace_document"
TBL_TRACE_ARCHIVE_STATE = "trace_archive_state"
CFG_PROJECT_TRACE_ARCHIVE = "trace_archive"
SOURCE_KIND_COPILOT_TRANSCRIPT = "copilot_transcript"
# FR-4 redaction floor: index = strictness rank (higher wins). The archive
# stores under the STRICTER of the config-resolved mode and the mode the
# session's ingest recorded — never looser.
REDACTION_STRICTNESS = (REDACT_NONE, REDACT_CODE, REDACT_METADATA_ONLY)
# Search result limits. With the E10 Slice B index the max is a ranked
# top-N (best first), not the arbitrary truncation the Slice A ordering
# gave it; the fallback path keeps the Slice A meaning.
SEARCH_DEFAULT_LIMIT = 50
SEARCH_MAX_LIMIT = 500

# ── Trace search index (E10 Slice B, issue #65) ────────────────────────
# Tokenized + ranked search. The index NEVER holds its own copy of trace
# text: sqlite uses an FTS5 external-content table (index only, rows read
# back from trace_document) and postgres a GENERATED column derived from
# trace_document.content. Both consequences are deliberate — a policy
# purge of a trace row removes it from the index by the same statement,
# and no redaction floor can be stale in one store but not the other.
TBL_TRACE_DOCUMENT_FTS = "trace_document_fts"
COL_TRACE_CONTENT_TSV = "content_tsv"
IDX_TRACE_CONTENT_TSV = "idx_trace_content_tsv"
# Stemming is an explicit choice, not a property of FTS: sqlite's default
# `unicode61` does NOT stem, and postgres stems per text-search config.
# These two are chosen to agree (English, Porter) and are asserted to.
FTS5_TOKENIZER = "porter unicode61"
PG_TEXT_SEARCH_CONFIG = "english"
# Which index backs a store, resolved at run time (FTS5 is a compile-time
# sqlite option and is not guaranteed present).
SEARCH_INDEX_FTS5 = "fts5"
SEARCH_INDEX_TSVECTOR = "tsvector"
SEARCH_INDEX_NONE = "none"

#: Upper bound for the read-only similarity/cluster API surfaces
#: (#293 FR-B). Range-guarding lives at the endpoint signature so an
#: existing tool contract is not altered by a UI slice.
SIMILAR_MAX_LIMIT = 100
SEARCH_SNIPPET_CHARS = 120

# mtime comparison tolerance shared by BOTH incremental walks (ingest_state
# and trace_archive_state) — the two gates must agree or they drift apart.
MTIME_EPSILON = 1e-6

# ── API request admission (#103) ───────────────────────────────────────
# The API has no authentication and binds loopback, but loopback does not
# stop a BROWSER: a page using DNS rebinding (attacker.com re-resolved to
# 127.0.0.1) reaches the API same-origin, so CORS never applies. Host
# validation is the control that closes that path — a browser always sets
# Host from the URL, so page script cannot forge it.
#
# NOTE (IPv6): Starlette's TrustedHostMiddleware compares
# `host.split(":")[0]`, which yields "[" for an IPv6 literal like
# "[::1]:8765" — IPv6 hosts CANNOT be allowlisted here. Moot while
# api/serve.py binds IPv4 127.0.0.1; revisit if that ever becomes "::".
API_ALLOWED_HOSTS = ("127.0.0.1", "localhost")

# The Studio's browser origins are built from these hosts plus the ACTUAL
# --ui-port (see api/server.studio_origins), so running the Studio on a
# non-default port is not silently broken. Used for BOTH the CORS allowlist
# and the Origin guard, so the two can never drift apart.
STUDIO_ORIGIN_HOSTS = ("localhost", "127.0.0.1")
DEFAULT_UI_PORT = 3000  # keep in sync with cli.py's --ui-port default

# Methods exempt from the Origin check. GET/HEAD are safe; everything else
# (POST/PUT/PATCH/DELETE/OPTIONS) is checked, so new state-changing routes
# are covered without maintaining a route list.
ORIGIN_SAFE_METHODS = frozenset({"GET", "HEAD"})
MSG_ORIGIN_NOT_ALLOWED = "Origin not allowed"
# The ONE curated 500 detail. A route that lets an unexpected exception
# escape hands the caller a stack trace (CodeQL py/stack-trace-exposure)
# — the same class of leak the probe's closed error set exists to
# prevent, where a driver message carried hosts, IPs and usernames.
# The exception is LOGGED in full; only this constant is returned.
MSG_INTERNAL_ERROR = "Internal error. See the server log for details."


# ── Connection-probe diagnostics (#100) ────────────────────────────────
# /api/settings/test-connection must never echo driver exception text: a
# real Postgres failure carries hostname, IP, port, database and username,
# and the endpoint accepts a CALLER-SUPPLIED DSN. Every failure therefore
# maps to one of this closed set, and the response carries ONLY these
# curated messages. Full detail goes to the server log instead.
PROBE_ERR_DRIVER_MISSING = "driver_missing"
PROBE_ERR_BAD_DSN = "bad_dsn"
PROBE_ERR_AUTH_FAILED = "auth_failed"
PROBE_ERR_UNREACHABLE = "unreachable"
PROBE_ERR_DATABASE_MISSING = "database_missing"
PROBE_ERR_PERMISSION_DENIED = "permission_denied"
PROBE_ERR_UNKNOWN = "unknown"
# Pre-connection rejections (#101). The endpoint takes a caller-supplied
# DSN, so what it will ATTEMPT is constrained before any connection: only
# known schemes, only loopback or the configured host, and — because
# probing a fresh sqlite path used to CREATE a database file at an
# arbitrary location — only sqlite files that already exist.
PROBE_ERR_SCHEME_NOT_ALLOWED = "scheme_not_allowed"
PROBE_ERR_HOST_NOT_ALLOWED = "host_not_allowed"
PROBE_ERR_SQLITE_FILE_MISSING = "sqlite_file_missing"
# A path in the legacy home is never opened (#594): the store there is
# unmigrated, and CCT no longer reads or tests it.
PROBE_ERR_LEGACY_HOME = "legacy_home"
# The probe must never be able to modify the target. SQLite gets that at
# the file open (mode=ro); PostgreSQL has no open-time mode, so the
# session is set read-only and VERIFIED. If it cannot be established the
# probe REFUSES — failing open would leave the database writable exactly
# on the connections where the protection did not take.
PROBE_ERR_READ_ONLY_UNAVAILABLE = "read_only_unavailable"

PROBE_ERROR_MESSAGES = {
    PROBE_ERR_DRIVER_MISSING:
        "PostgreSQL driver not installed — run: pip install psycopg",
    PROBE_ERR_BAD_DSN:
        "DSN is empty or not a supported format "
        "(sqlite:///… or postgresql://…).",
    PROBE_ERR_AUTH_FAILED:
        "Authentication failed — check the username and password in the DSN.",
    PROBE_ERR_UNREACHABLE:
        "Could not reach the database host — check the host and port in the "
        "DSN, and that the server is running.",
    PROBE_ERR_DATABASE_MISSING:
        "The database does not exist (or the SQLite path is not writable).",
    PROBE_ERR_PERMISSION_DENIED:
        "Connected, but the account lacks permission to create or read the "
        "schema.",
    PROBE_ERR_UNKNOWN:
        "Connection failed. See the server log for details.",
    PROBE_ERR_SCHEME_NOT_ALLOWED:
        "Unsupported DSN scheme — use sqlite:… or postgresql://…",
    PROBE_ERR_HOST_NOT_ALLOWED:
        "Host not allowed — this endpoint only tests localhost or the "
        "database host already configured.",
    PROBE_ERR_SQLITE_FILE_MISSING:
        "That SQLite database file does not exist yet — save the "
        "configuration and run ingest to create it.",
    PROBE_ERR_LEGACY_HOME:
        "That SQLite database is in the old home, which CCT no longer reads. "
        "Move it with: cct home migrate, then use its new path.",
    PROBE_ERR_READ_ONLY_UNAVAILABLE:
        "Could not put the connection into read-only mode, so the test was "
        "refused — a connection test must never be able to modify the "
        "database.",
}

# Schemes the probe will attempt at all (#101). Compared case-normalized.
SCHEME_SQLITE = "sqlite"
PROBE_ALLOWED_SCHEMES = (SCHEME_SQLITE, "postgresql", "postgres")
# Loopback host NAMES always allowed, alongside the CONFIGURED DSN's host.
# Only the name lives here: loopback IP ADDRESSES in every notation
# (127.0.0.1, 127.0.0.2, expanded ::1) are matched semantically by
# db_test._is_loopback_host, so listing the canonical IPs here too would be
# redundant. Extra config-declared hosts are deliberately deferred.
PROBE_LOOPBACK_HOSTS = ("localhost",)

# libpq reads a connection URI's query string as connection keywords, and
# some of them CHANGE WHICH SERVER is contacted — so a caller could smuggle
# a target past the host allowlist via `?host=…`, `?hostaddr=…`, or a
# `?service=…` that pulls the host from a file (#101 follow-up). When psycopg
# is installed the effective host is read from libpq's OWN parser and this
# list is unused; it is the fallback for environments without psycopg, where
# only the raw query can be inspected. Compared lowercased.
PROBE_DSN_REDIRECT_PARAMS = ("host", "hostaddr", "service")

# Signals matched (lowercased, on WORD BOUNDARIES — see db_test._word_re)
# against the driver's message for CLASSIFICATION ONLY; the matched text is
# never returned. A signature is either a phrase, or a TUPLE of phrases that
# must ALL be present. The tuple form matters because Postgres interpolates
# identifiers: `role "alice" does not exist` and `database "prod" does not
# exist` differ only by the noun, so a bare "does not exist" would
# misclassify auth failures. Boundary matching matters for the same reason
# in the other direction: bare `role` occurs inside `role_store`.
# First match wins, so order is significant.
PROBE_ERROR_SIGNATURES = (
    (PROBE_ERR_AUTH_FAILED, (
        "password authentication failed", "authentication failed",
        "no password supplied", ("role", "does not exist"),
    )),
    (PROBE_ERR_UNREACHABLE, (
        "could not connect", "connection refused", "could not translate host",
        "name or service not known", "timeout expired", "connection timed out",
        "network is unreachable", "server closed the connection",
    )),
    (PROBE_ERR_DATABASE_MISSING, (
        ("database", "does not exist"), "unable to open database file",
        "no such file or directory",
    )),
    (PROBE_ERR_PERMISSION_DENIED, (
        "permission denied", "must be owner", "readonly database",
        "attempt to write a readonly database", "access denied",
    )),
)
