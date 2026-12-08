-- session_analytics core relational schema.
--
-- Portable across PostgreSQL (production + CI service container) and SQLite
-- (zero-infra unit tests). The ONLY dialect difference is the auto-increment
-- primary key, written as the ``{PK}`` placeholder and substituted by
-- relational/schema.py. Foreign-key columns are plain BIGINT (INTEGER
-- affinity under SQLite). Timestamps are ISO-8601 TEXT for portability —
-- duration is computed in Python, never via DB date math.

CREATE TABLE IF NOT EXISTS schema_version (
    version     INTEGER NOT NULL,
    applied_at  TEXT
);

-- E1 multi-tenant developer registry.
CREATE TABLE IF NOT EXISTS developer (
    id           {PK},
    developer_id VARCHAR(100) NOT NULL UNIQUE,
    display_name VARCHAR(200)
);

CREATE TABLE IF NOT EXISTS copilot_session (
    id                {PK},
    copilot           VARCHAR(30) NOT NULL,
    session_id        VARCHAR(200) NOT NULL,
    project_path      VARCHAR(1000),
    model             VARCHAR(100),
    agent_profile     VARCHAR(100),
    phase             VARCHAR(20),
    developer_id      VARCHAR(100) NOT NULL DEFAULT 'local',  -- E1
    turn_count        INTEGER NOT NULL DEFAULT 0,
    tool_call_count   INTEGER NOT NULL DEFAULT 0,
    error_count       INTEGER NOT NULL DEFAULT 0,
    started_at        TEXT,
    ended_at          TEXT,
    duration_seconds  INTEGER,
    redaction_mode    VARCHAR(20) NOT NULL DEFAULT 'code',    -- E8
    content_redacted  BOOLEAN NOT NULL DEFAULT TRUE,          -- E8
    benchmark_run_dir VARCHAR(1000),                          -- E9
    session_embedding TEXT,                                   -- E2 (nullable)
    source            VARCHAR(20) NOT NULL DEFAULT 'local',
    -- #371 A4: the harness the session ran under, captured at SessionStart
    -- by harness-stamp.sh and joined at ingest by session id; cli_version
    -- from the transcript. All NULL = unstamped (no ledger line: Pi, Aider,
    -- plugin-only, or a session from before the hook was installed).
    -- harness_mixed: a later stamp or a second CLI version differed from
    -- the earliest; the earliest facts are kept, never the later ones.
    cli_version         VARCHAR(40),
    cct_version         VARCHAR(40),
    cct_sha             VARCHAR(40),
    instructions_digest VARCHAR(64),
    providers_digest    VARCHAR(64),
    harness_mixed       BOOLEAN,
    UNIQUE (copilot, session_id)
);

CREATE TABLE IF NOT EXISTS copilot_turn (
    id                  {PK},
    session_id          BIGINT NOT NULL REFERENCES copilot_session(id),
    sequence_num        INTEGER NOT NULL,
    role                VARCHAR(10) NOT NULL,
    content_preview     TEXT,
    content_length      INTEGER NOT NULL DEFAULT 0,
    has_tool_use        BOOLEAN NOT NULL DEFAULT FALSE,
    uuid                VARCHAR(100),
    parent_uuid         VARCHAR(100),
    is_sidechain        BOOLEAN NOT NULL DEFAULT FALSE,
    slash_command       VARCHAR(100),
    tokens_input        INTEGER,
    tokens_output       INTEGER,
    cache_read_tokens   INTEGER,
    cache_write_tokens  INTEGER,
    model               VARCHAR(100),                          -- E5 (nullable, per-message + session fallback)
    cost_usd            DOUBLE PRECISION,                      -- E5 (nullable)
    cost_price_version  VARCHAR(50),                            -- E5 (nullable, effective_date that priced this turn)
    timestamp           TEXT
);

CREATE TABLE IF NOT EXISTS copilot_tool_call (
    id            {PK},
    turn_id       BIGINT NOT NULL REFERENCES copilot_turn(id),
    tool_use_id   VARCHAR(100),
    tool_name     VARCHAR(80) NOT NULL,
    tool_name_raw VARCHAR(100),
    input_preview TEXT,
    sequence_num  INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS copilot_tool_result (
    id            {PK},
    tool_call_id  BIGINT NOT NULL REFERENCES copilot_tool_call(id),
    status        VARCHAR(20),
    -- schema 15 (#583): nullable. NULL = the outcome was not reported
    -- (a tool that completed with no exit status); never stored as FALSE.
    is_error      BOOLEAN,
    output_length INTEGER,
    error_message TEXT,
    completed_at  TEXT                    -- schema 8 (#371 A1): the result record's timestamp
);

CREATE TABLE IF NOT EXISTS copilot_file_access (
    id           {PK},
    session_id   BIGINT NOT NULL REFERENCES copilot_session(id),
    turn_id      BIGINT REFERENCES copilot_turn(id),
    tool_call_id BIGINT REFERENCES copilot_tool_call(id),
    file_path    VARCHAR(1000) NOT NULL,
    access_type  VARCHAR(10),
    language     VARCHAR(30)
);

CREATE TABLE IF NOT EXISTS copilot_error (
    id            {PK},
    session_id    BIGINT NOT NULL REFERENCES copilot_session(id),
    turn_id       BIGINT REFERENCES copilot_turn(id),
    tool_call_id  BIGINT REFERENCES copilot_tool_call(id),
    error_type    VARCHAR(200),
    error_message TEXT,
    tool_name     VARCHAR(80),
    is_recovered  BOOLEAN NOT NULL DEFAULT FALSE
);

-- E9 outcomes (#92): one row per benchmark attempt directory, written by
-- ``correlate`` from the attempt's score.json. Carries the STABLE identity
-- (benchmark_id/task_id/backend_id/run_id/attempt — survives runs-tree
-- pruning) alongside the outcome; ``session_ref`` is the linked analytics
-- session (NULL for unmatched / out-of-scope-backend attempts). New table
-- (not new columns) on purpose: apply_ddl's CREATE IF NOT EXISTS re-run
-- lands it on existing databases with no migration.
CREATE TABLE IF NOT EXISTS benchmark_result (
    id                {PK},
    run_dir           VARCHAR(1000) NOT NULL UNIQUE,
    benchmark_id      VARCHAR(100),
    task_id           VARCHAR(200),
    backend_id        VARCHAR(50),
    run_id            VARCHAR(50),
    attempt           INTEGER,
    result            VARCHAR(20),
    tests_passed      BOOLEAN,
    lint_passed       BOOLEAN,
    typecheck_passed  BOOLEAN,
    elapsed_seconds   DOUBLE PRECISION,
    files_changed     INTEGER,
    lines_added       INTEGER,
    lines_removed     INTEGER,
    session_ref       BIGINT REFERENCES copilot_session(id),
    ingested_at       TEXT
);

-- E10 Slice A (#98): durable, redaction-safe trace archive. One row per
-- archived TURN (D-granularity); ``content`` is REDACTED full text — the
-- archive never stores raw content (redact_text runs before every write,
-- under the STRICTER of the config-resolved mode and the session's recorded
-- ingest mode). Populated only for projects with the explicit
-- ``trace_archive: true`` opt-in. New table on purpose: apply_ddl's
-- CREATE IF NOT EXISTS re-run lands it with no migration.
-- Anchoring note: turns are keyed by (session_ref, sequence_num), NOT by
-- copilot_turn.id — re-ingest DELETEs and reinserts turn rows with fresh
-- ids (store._delete_children), so an id-based FK would make re-ingest of
-- any archived session fail, and id anchoring would silently mis-attach
-- across re-ingests. sequence_num is the identity ingest itself keys turns
-- by; join copilot_turn via (session_id, sequence_num) when needed.
CREATE TABLE IF NOT EXISTS trace_document (
    id             {PK},
    session_ref    BIGINT NOT NULL REFERENCES copilot_session(id),
    sequence_num   INTEGER NOT NULL,
    source_kind    VARCHAR(30) NOT NULL,
    content        TEXT,
    content_hash   VARCHAR(64),
    source_path    VARCHAR(1000),
    redaction_mode VARCHAR(20) NOT NULL,
    archived_at    TEXT,
    UNIQUE (session_ref, sequence_num, source_kind)
);

-- E10 Slice A: archive-walk bookkeeping, ingest_state-shaped but separate
-- (D-bookkeeping) — a source can be ingested but not archived and vice
-- versa; the two walks gate independently.
CREATE TABLE IF NOT EXISTS trace_archive_state (
    id               {PK},
    copilot          VARCHAR(30) NOT NULL,
    source_file      VARCHAR(1000) NOT NULL,
    last_mtime       DOUBLE PRECISION NOT NULL DEFAULT 0,
    last_session_id  VARCHAR(200),
    archived_at      TEXT,
    UNIQUE (copilot, source_file)
);

-- Incremental-ingest bookkeeping.
CREATE TABLE IF NOT EXISTS ingest_state (
    id               {PK},
    copilot          VARCHAR(30) NOT NULL,
    source_file      VARCHAR(1000) NOT NULL,
    last_mtime       DOUBLE PRECISION NOT NULL DEFAULT 0,
    last_byte_offset BIGINT NOT NULL DEFAULT 0,
    last_session_id  VARCHAR(200),
    ingested_at      TEXT,
    UNIQUE (copilot, source_file)
);
