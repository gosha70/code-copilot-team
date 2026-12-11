-- The record contract's step model, stored beside the copilot_* tables
-- (#583, schema 15). The copilot_* tables keep backing every page; the
-- Studio rule decides which steps become turns, tool calls and results
-- there. These tables hold every step a source yields, including the
-- thought, permission, lifecycle, usage, delegation and error steps that
-- no page shows and no count includes.
--
-- Everything stored here has passed the session's redaction mode first
-- (rule 7): text, input, output and string attributes are redacted the
-- way turns, tool inputs and tool results are, and capabilities_json is
-- recomputed after redaction (redaction.capabilities_after).

-- One row per stored session: the record's own fields. JSON columns hold
-- agentic_records.model.to_dict of the nested values; compat.* attributes
-- are not stored (their content is in copilot_session and its metadata).
CREATE TABLE IF NOT EXISTS agent_record (
    id                {PK},
    session_ref       BIGINT NOT NULL UNIQUE REFERENCES copilot_session(id),
    kind              VARCHAR(20) NOT NULL,
    kind_basis        TEXT NOT NULL,
    driver            VARCHAR(20) NOT NULL,
    role              TEXT,
    agent             TEXT,
    effort            TEXT,
    engine            TEXT,
    status            TEXT,
    stop_reason       TEXT,
    run_key           TEXT,
    capabilities_json TEXT NOT NULL,
    usage_json        TEXT,
    harness_json      TEXT,
    artifacts_json    TEXT,
    lineage_json      TEXT,
    attributes_json   TEXT
);

-- One row per Step. exit_status, ts and duration_ms live here, not on
-- copilot_tool_result (plan D20). is_error NULL means the outcome was not
-- reported. turn_seq is the sequence_num of the copilot_turn the step
-- belongs to under the Studio rule, NULL for a step that is not part of
-- a turn. Every integer a source can supply (seq, exit_status, duration_ms,
-- parent_seq) is BIGINT: a Windows exit code or a duration in ms passes
-- 32 bits. The pipeline refuses a value beyond 64 bits before the store.
CREATE TABLE IF NOT EXISTS agent_step (
    id              {PK},
    session_ref     BIGINT NOT NULL REFERENCES copilot_session(id),
    seq             BIGINT NOT NULL,
    step_type       VARCHAR(20) NOT NULL,
    actor           VARCHAR(20) NOT NULL,
    ts              TEXT,
    ts_basis        VARCHAR(20) NOT NULL,
    text            TEXT,
    tool_name_raw   TEXT,
    tool_name       TEXT,
    call_id         TEXT,
    input           TEXT,
    output          TEXT,
    exit_status     BIGINT,
    is_error        BOOLEAN,
    duration_ms     BIGINT,
    parent_seq      BIGINT,
    turn_seq        BIGINT,
    usage_json      TEXT,
    attributes_json TEXT,
    UNIQUE (session_ref, seq)
);

CREATE INDEX IF NOT EXISTS idx_agent_step_session ON agent_step(session_ref);
