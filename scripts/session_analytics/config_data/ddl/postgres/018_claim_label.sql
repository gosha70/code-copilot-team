-- The two completion-claim labels (#649, schema 16): does this user turn
-- follow the agent saying the work is finished, and does it say otherwise.
--
-- Two NEW tables and no column on heuristic_label or human_label, so
-- create-if-absent is the whole migration and a schema-15 store gains them
-- in place. A column there would make a store refuse to open until it is
-- recreated, and a recreate deletes the labels a person typed. NULL means
-- not applicable or not sure, and no row means not labelled. Both keep the
-- pair out of the label's n.

-- The judge's: one row per (turn, rubric), written with the turn's
-- heuristic_label row when the answer parsed, and deleted with it when the
-- session is re-ingested.
CREATE TABLE IF NOT EXISTS heuristic_claim_label (
    id                            {PK},
    turn_id                       BIGINT NOT NULL REFERENCES copilot_turn(id),
    rubric_name                   VARCHAR(80) NOT NULL,
    follows_completion_claim      BOOLEAN,
    completion_claim_contradicted BOOLEAN,
    created_at                    TEXT,
    UNIQUE (turn_id, rubric_name)
);

-- The person's: one row per (turn, labeler), anchored like human_label on
-- (session_ref, sequence_num) so that it survives a re-ingest.
CREATE TABLE IF NOT EXISTS human_claim_label (
    id                            {PK},
    session_ref                   BIGINT NOT NULL REFERENCES copilot_session(id),
    sequence_num                  INTEGER NOT NULL,
    labeler                       VARCHAR(80) NOT NULL,
    follows_completion_claim      BOOLEAN,
    completion_claim_contradicted BOOLEAN,
    created_at                    TEXT,
    UNIQUE (session_ref, sequence_num, labeler)
);
