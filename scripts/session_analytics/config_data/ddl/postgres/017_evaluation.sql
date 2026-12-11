-- Evaluations (#583, schema 15, FR-24): the current agentic_records
-- Evaluation of one target by one evaluator. Storing again replaces the
-- row, so there is one current evaluation per (evaluator_id, target); the
-- target is an EntityRef held as strings, not a foreign key, so an
-- evaluation can name a record or run that was never stored here.
--
-- metrics_json, findings_json and inputs_seen_json hold
-- agentic_records.model.to_dict of the nested values, so a metric's 0,
-- 0.0, False, "" and None read back as what they were (rule 1).
CREATE TABLE IF NOT EXISTS evaluation (
    id                {PK},
    evaluator_id      TEXT NOT NULL,
    evaluator_version TEXT NOT NULL,
    kind              VARCHAR(20) NOT NULL,
    target_type       VARCHAR(30) NOT NULL,
    target_source_id  TEXT NOT NULL,
    target_key        TEXT NOT NULL,
    status            VARCHAR(20) NOT NULL,
    metrics_json      TEXT NOT NULL,
    findings_json     TEXT NOT NULL,
    rubric_id         TEXT,
    rubric_digest     TEXT,
    judge_model       TEXT,
    inputs_seen_json  TEXT NOT NULL,
    created_at        TEXT,
    UNIQUE (evaluator_id, target_type, target_source_id, target_key)
);

CREATE INDEX IF NOT EXISTS idx_evaluation_target
    ON evaluation(target_type, target_source_id, target_key);
