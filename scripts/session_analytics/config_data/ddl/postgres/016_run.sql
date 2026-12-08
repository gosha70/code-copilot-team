-- Runs, expectations and observations (#583, schema 15, FR-16): a home
-- for agentic_records.model.Run independent of any producer. A run is
-- identified by (source_id, run_key); upsert_run replaces its agents,
-- subjects, expectations and the observations it carries wholesale, so
-- the stored facts always equal what the source yielded.
--
-- JSON columns hold agentic_records.model.to_dict of the nested values.

CREATE TABLE IF NOT EXISTS run (
    id              {PK},
    source_id       TEXT NOT NULL,
    run_key         TEXT NOT NULL,
    workflow        TEXT NOT NULL,
    job_type        TEXT,
    trigger         TEXT,
    harness_json    TEXT,
    started_at      TEXT,
    ended_at        TEXT,
    outcome         TEXT,
    usage_json      TEXT,
    artifacts_json  TEXT,
    attributes_json TEXT,
    ingested_at     TEXT,
    UNIQUE (source_id, run_key)
);

-- One row per AgentSlot, in the run's order (read back by id). The record
-- is addressed by its EntityRef, not a foreign key: a run may name a record
-- that was never ingested. seq is AgentSlot.seq, unique within the run.
CREATE TABLE IF NOT EXISTS run_agent (
    id               {PK},
    run_ref          BIGINT NOT NULL REFERENCES run(id),
    seq              INTEGER NOT NULL,
    role             TEXT,
    record_type      VARCHAR(30) NOT NULL,
    record_source_id TEXT NOT NULL,
    record_key       TEXT NOT NULL,
    UNIQUE (run_ref, seq)
);

-- The set of subjects a run worked on, replaced wholesale.
CREATE TABLE IF NOT EXISTS run_subject (
    id      {PK},
    run_ref BIGINT NOT NULL REFERENCES run(id),
    type    TEXT NOT NULL,
    key     TEXT NOT NULL,
    url     TEXT,
    UNIQUE (run_ref, type, key)
);

CREATE TABLE IF NOT EXISTS run_expectation (
    id               {PK},
    run_ref          BIGINT NOT NULL REFERENCES run(id),
    expectation_id   TEXT NOT NULL,
    source           TEXT NOT NULL,
    statement_digest TEXT,
    statement        TEXT,
    authority        VARCHAR(20) NOT NULL,
    UNIQUE (run_ref, expectation_id)
);

-- A fact about the work, at a time, from an authority. The target is an
-- EntityRef held as strings, not a foreign key, so an observation can
-- precede or outlive the run row (change.merged, a human verdict).
--
-- Two kinds of row share the table, told apart by ordinal alone:
--   carried: ordinal is NOT NULL, its position in Run.observations, and
--     run_ref is the run that carried it (whatever its target). Replaced
--     wholesale by upsert_run, read back by load_run, unique per run.
--   added:   ordinal is NULL (add_observation), run_ref is the target run
--     when the target is a stored run, else NULL. That holds at insert
--     time only: upsert_run sets run_ref on the rows added before the run
--     was stored, once it is. Never otherwise touched by upsert_run,
--     never part of load_run.
-- A reader of one run's carried observations therefore asks for run_ref
-- AND ordinal IS NOT NULL; a reader of a target asks by target columns.
--
-- value_type is bool, int, float, str or null, and exactly one of
-- value_bool / value_num / value_text holds the value (none for null),
-- so it reads back with its Python type: bool in value_bool, str in
-- value_text, int and float in value_num, except an int beyond 2**53 or a
-- non-finite float, which DOUBLE PRECISION cannot hold exactly, kept as
-- text in value_text.
CREATE TABLE IF NOT EXISTS observation (
    id               {PK},
    run_ref          BIGINT REFERENCES run(id),
    target_type      VARCHAR(30) NOT NULL,
    target_source_id TEXT NOT NULL,
    target_key       TEXT NOT NULL,
    ordinal          INTEGER,
    name             TEXT NOT NULL,
    value_type       VARCHAR(10) NOT NULL,
    value_bool       BOOLEAN,
    value_num        DOUBLE PRECISION,
    value_text       TEXT,
    authority        VARCHAR(20) NOT NULL,
    observed_at      TEXT,
    final            BOOLEAN NOT NULL,
    expectation_id   TEXT,
    state            VARCHAR(20),
    evidence_json    TEXT,
    attributes_json  TEXT
);

CREATE INDEX IF NOT EXISTS idx_run_agent_run ON run_agent(run_ref);
CREATE INDEX IF NOT EXISTS idx_run_subject_run ON run_subject(run_ref);
CREATE INDEX IF NOT EXISTS idx_run_expectation_run ON run_expectation(run_ref);
CREATE INDEX IF NOT EXISTS idx_observation_target
    ON observation(target_type, target_source_id, target_key);
CREATE INDEX IF NOT EXISTS idx_observation_run ON observation(run_ref);
-- NULL ordinals (added observations) are distinct in both dialects, so
-- this keeps carried observations apart without limiting added ones.
CREATE UNIQUE INDEX IF NOT EXISTS idx_observation_carried
    ON observation(run_ref, ordinal);
