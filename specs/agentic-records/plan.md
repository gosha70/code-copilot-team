---
feature_id: agentic-records
spec_mode: full
risk_category: schema
justification: |
  A versioned contract other tools pin, a new installable package, a
  migration of every Session Analytics adapter onto it, eight new store
  tables, two removed table families, a nullable column, a schema bump and
  a new source. It touches ingest, threads, expectations, auto-build
  verdicts, correlate, feedback, the judge and the CLI. Full mode per the
  issue ("spec_mode: full. This is a contract other tools pin").
status: approved
date: 2026-12-07
origin:
  issue: gosha70/code-copilot-team#583
  urls:
    - https://github.com/gosha70/code-copilot-team/issues/583
  transcripts:
    - specs/agentic-records/origin/2026-12-07-issue-583.md
    - specs/agentic-records/origin/2026-12-07-owner-auto-build-instruction.md
  origin_claim: |
    "Extract a small, versioned, installable contract package,
    agentic-records (import agentic_records). It has no third-party
    dependencies. Session Analytics becomes its first consumer" (issue
    #583). The owner: "try to build this without a human in-the-loop ...
    You are allowed to create a worktree, commit, and push, BUT NOT MERGE"
    (2026-12-07). The whole issue is one run and one pull request.
---

# Plan: agentic-records

**Approval.** Approved 2026-12-07 by the orchestrating session under the
owner's instruction of the same day
(`origin/2026-12-07-owner-auto-build-instruction.md`): no human in the
loop, plan approval delegated. One correction pass was applied after
review (offline-install procedure, verifier form, OD1–OD6). The owner
reviews the result at the pull request, which the run never merges.

The spec (`spec.md`) is the normative text; the origin snapshot
`origin/2026-12-07-issue-583.md` is normative for the record and protocol
definitions. This plan says how the build gets there, phase by phase,
and records every decision the origin and the code did not settle.

## Deliverables

Ten phases, one commit each, each leaving the driver's test command
green. Sizes are estimated changed lines including tests and JSON.

### Phase 1 — package foundation (FR-1..FR-6) · ~2,300 lines

New:
- `packages/agentic-records/pyproject.toml` — setuptools backend
  (`requires = ["setuptools>=61"]`), `[project]` name/version/
  `requires-python`/`dependencies = []`/`license = {text = "MIT"}`,
  `[tool.setuptools.packages.find] include = ["agentic_records*"]`,
  package data for `schemas/*.json`, `vocab/*.json`, `builtin/*.json`.
- `agentic_records/__init__.py` — re-exports `CONTRACT_VERSION` and the
  public names of `model` and `protocols`.
- `agentic_records/model.py` — the origin draft plus the Key Entities
  deviations (`to_dict`, `from_dict`, `ref_of`, `step_key`, constants;
  `LogEvent.ts: Optional[str]`).
- `agentic_records/protocols.py` — `RecordRef`, `Loaded`, `EvalContext`,
  the five protocols (`run_evaluator` arrives in phase 8).
- `agentic_records/vocab/__init__.py` — `load_tool_names()`,
  `canonical_tool_name(raw)` (case-insensitive, unmapped → lowercased),
  `load_activities()` with structural validation; resources read through
  `importlib.resources` so an installed copy works.
- `agentic_records/vocab/tool-names.json` — `git mv` of
  `scripts/session_analytics/config_data/tool-name-map.json`, entries
  unchanged (its `_comment` may name the new path).
- `agentic_records/vocab/activities.json` — the structure in the spec's
  Key Entities, covering every `StepType`, the canonical tool ids in
  `tool-names.json`, and the observation names this feature emits
  (`change.verdict`, `change.merged`, `check.*`, `verifier.*`,
  `benchmark.*`, `finding.*`, `*`).
- `agentic_records/schemas/{agent_record,run,observation,feedback,evaluation,log_event,process_definition}.v1.json`.
- `packages/agentic-records/tests/test_ar_model.py`, `test_ar_schemas.py`,
  `test_ar_vocab.py`, `test_ar_protocols.py`, `test_ar_install.py`
  (no `__init__.py` in `tests/`; see D28).
- `scripts/session_analytics/tests/test_contract_vocab.py`,
  `test_contract_protocols.py`.

Changed:
- `scripts/session_analytics/__init__.py` — the import bootstrap (D11).
- `scripts/session_analytics/normalize/tool_names.py` — read the map via
  `agentic_records.vocab`; drop `_MAP_FILE`.
- `scripts/session_analytics/config.py` — `load_map` docstring no longer
  names `tool-name-map.json`.
- Deleted: `scripts/session_analytics/config_data/tool-name-map.json`.
- `.github/workflows/session-analytics-smoke.yml` — `paths` gains
  `packages/agentic-records/**`; the unittest step's `PYTHONPATH` becomes
  `scripts:packages/agentic-records:.`; a new job `agentic-records`
  (ubuntu-latest, `timeout-minutes: 5`, `actions/setup-python@v5` with
  `python-version: '3.11'`) installs the install test's build tools
  (`python -m pip install setuptools wheel`) and runs
  `PYTHONPATH=packages/agentic-records python3 -m unittest discover -s packages/agentic-records/tests -v`.
- `scripts/session_analytics/README.md` "Tests" block — the new
  `PYTHONPATH` (one line; the rest of the docs are phase 10).

### Phase 2 — transition layer and conformance kit (FR-7, FR-8) · ~1,500

New:
- `agentic_records/compat.py` — the legacy dataclasses moved verbatim
  from `session_analytics/contracts.py` (`SessionRef`, `RawToolCall`,
  `RawTurn`, `RawHarnessStamp` (was `HarnessStamp`), `RawSession`);
  `CCT_HARNESS_ID = "cct"`; `from_raw_session(raw, *, capabilities,
  kind=Kind.UNKNOWN, driver=Driver.UNKNOWN, kind_basis=...)`;
  `to_raw_session(record)`; `group_turns(record)` (the Studio rule, used
  by `to_raw_session` and by the store in phase 4); `to_record_ref`,
  `to_session_ref`; `LegacyAdapterSource(adapter)` (a `RecordSource` over
  any object with `copilot_id`, `capabilities`, `discover(root)`,
  `load(ref) -> RawSession`; exposes `.adapter`);
  `SourceSessionAdapter(source)` (the reverse view, for legacy callers:
  `discover` → `SessionRef`s, `load` → the `RawSession` of the record whose
  `native_id` equals the ref's). Mapping rules in D12.
- `agentic_records/testing.py` — `assert_source_conforms(source, root)`
  returning a summary dict; `sample_agent_record()`, `sample_run()`,
  `sample_records()` (one of every record type, used by FR-4's sample
  check and by consumers).
- `packages/agentic-records/tests/test_ar_compat.py`,
  `test_ar_testing.py`; `test_ar_schemas.py` gains `TestSchemaSamples`.
- `scripts/session_analytics/tests/test_contract_compat.py`.

Changed:
- `scripts/session_analytics/contracts.py` — the five legacy types are
  imported from `agentic_records.compat` and re-exported under their
  names (`RawHarnessStamp as HarnessStamp`); `SessionAdapter` stays here,
  unchanged in this phase. No behaviour change anywhere.

### Phase 3 — registry, capabilities, defect 1 (FR-9..FR-12) · ~1,800

New:
- `agentic_records/registry.py` — four registries keyed by id holding
  zero-argument factories; `register_*`, `get_*`, `list_*_ids`,
  `list_sources()`, `load_entry_points()` (groups
  `agentic_records.sources|evaluators|projectors|sinks`, via
  `importlib.metadata.entry_points(group=...)`; D23),
  `DuplicateRegistrationError(RuntimeError)`, `UnknownSourceError(LookupError)`,
  `_reset_for_tests()`.
- `packages/agentic-records/tests/test_ar_registry.py`.
- `scripts/session_analytics/tests/test_contract_sources.py`,
  `test_lineage_gate.py`.

Changed:
- `session_analytics/contracts.py` — `SessionAdapter.capabilities:
  Capabilities` replaces `exposes_turn_identity` (keep the comment's
  reasoning: no default may answer for a source).
- `adapters/claude_code.py`, `adapters/aider.py`, `adapters/pi.py` —
  `capabilities = Capabilities(...)` per the Capabilities table; the
  `exposes_turn_identity` attribute and its comment move to the
  capability.
- `session_analytics/registry.py` — delegates: `register_adapter(id,
  factory)` → `register_source(id, lambda: LegacyAdapterSource(factory()))`;
  `register_source` re-exported for native sources; `get_source(id)`;
  `get_adapter(id)` returns the legacy adapter for a `LegacyAdapterSource`
  and a `SourceSessionAdapter` otherwise; `list_adapter_ids()` = every
  registered source id minus `C.DEDICATED_RUN_SOURCES` (D22);
  `UnknownAdapterError` stays (raised for an unknown id);
  `_reset_for_tests()` also resets the package registry.
- `session_analytics/_register.py` — after the built-ins and judges:
  `agentic_records.registry.load_entry_points()`; the module comment no
  longer says registration is only by editing this file.
- `session_analytics/ingest/pipeline.py` — `ingest()` and
  `discover_sessions()` drive `get_source(id)`: `discover` → `RecordRef`s
  → `compat.to_session_ref` for `selection.apply`, `describe` and
  `incremental`; `load(to_record_ref(ref))` → for each `AgentRecord`:
  `raw = compat.to_raw_session(record)`, then today's per-session path
  (opt-out, redaction precedence, `upsert_session`, metadata, commit) and
  `threads.detect_for_session` ONLY when
  `record.capabilities.turn_identity is True`; `incremental.record_ingested`
  once per ref. Any other item type is counted in a new
  `IngestStats.records_skipped` and logged once at warning (phase 5
  stores runs). The Pi heartbeat sweep keeps using `get_adapter`.
- `session_analytics/threads.py` — `uuids_from_transcript`: `if not
  isinstance(record, dict): continue` after `json.loads`;
  `lineage_support(copilot)` reads `get_source(copilot).capabilities.turn_identity`
  (`True` → native; `False`/`None` → unsupported; unknown id →
  unsupported, as today); `backfill()` skips `known_sources` rows whose
  copilot does not declare `True`.
- `session_analytics/cli.py` `_cmd_list` — adds `"sources":
  list_sources()` (capabilities as a plain dict).
- Tests: `tests/test_threads.py` (~l.2330-2395) — the
  `exposes_turn_identity` tests become capability tests; any test that
  registers a custom adapter gives it a `capabilities`.

### Phase 4 — step store, defect 2, redaction (FR-13..FR-15) · ~1,500

New:
- `config_data/ddl/postgres/015_agent_record.sql` — `agent_record`
  (`session_ref BIGINT NOT NULL UNIQUE REFERENCES copilot_session(id)`,
  `kind`, `kind_basis`, `driver`, `role`, `agent`, `effort`, `engine`,
  `status`, `stop_reason`, `run_key`, `capabilities_json`, `usage_json`,
  `harness_json`, `artifacts_json`, `lineage_json`, `attributes_json`) and
  `agent_step` (`session_ref`, `seq`, `step_type`, `actor`, `ts`,
  `ts_basis`, `text`, `tool_name_raw`, `tool_name`, `call_id`, `input`,
  `output`, `exit_status INTEGER`, `is_error BOOLEAN`, `duration_ms
  INTEGER`, `parent_seq`, `turn_seq`, `usage_json`, `attributes_json`,
  `UNIQUE (session_ref, seq)`), plus an index on `agent_step(session_ref)`.
- `relational/records.py` — `load_agent_record(db, session_ref) ->
  AgentRecord` (stored, i.e. redacted, values; `Step.input` parsed back
  only for rows stored under `none`).
- `scripts/session_analytics/tests/test_agent_steps.py`.

Changed:
- `config_data/ddl/postgres/001_core.sql` — `copilot_tool_result.is_error
  BOOLEAN` (nullable, no default).
- `relational/db.py` — `_DDL_FILES` += 015; `_SCHEMA_VERSION = 15` with
  one comment block describing everything 15 adds and removes (later
  phases extend that one block, D18); a nullability check beside
  `_REQUIRED_COLUMNS` (`_NULLABLE_COLUMNS = (("copilot_tool_result",
  "is_error"),)`, SQLite `PRAGMA table_info` notnull flag, Postgres
  `information_schema.columns.is_nullable`) raising `SchemaMismatch` with
  the existing recreate remedy.
- `relational/store.py` — `upsert_agent_record(db, session_pk, record,
  redaction_mode)` writes both new tables (D24 redaction rules,
  `capabilities_after`); `_delete_children` deletes `agent_step` (and the
  `agent_record` row is upserted); `_insert_turn_tree` writes
  `is_error = tc.result_is_error` (None stays NULL), `status` =
  `error`/`success`/`C.STATUS_COMPLETED` (`"completed"`) for True/False/None,
  `error_message` only for True; `upsert_session`'s `error_count` is
  unchanged in meaning (counts True only).
- `agentic_records/compat.py` `to_raw_session` — a `tool_result` step
  with `output=None` gives `result_text=""` so the result row is written
  (D21).
- `ingest/redaction.py` — `capabilities_after(capabilities, mode)`.
- `ingest/pipeline.py` — after `upsert_session`, `store.upsert_agent_record`.
- `constants.py` — `STATUS_COMPLETED`, `TBL_AGENT_RECORD`, `TBL_AGENT_STEP`.
- `mcp/tools.py` trace-tree fold (~l.1200) already serves `is_error`
  NULL as `null`; verify, do not change the shape.

### Phase 5 — runs, observations, verdicts (FR-16, FR-17) · ~1,600

New:
- `config_data/ddl/postgres/016_run.sql` — `run` (`source_id`, `run_key`,
  `workflow`, `job_type`, `trigger`, `harness_json`, `started_at`,
  `ended_at`, `outcome`, `usage_json`, `artifacts_json`,
  `attributes_json`, `ingested_at`, `UNIQUE (source_id, run_key)`),
  `run_agent` (`run_ref`, `seq`, `role`, `record_type`,
  `record_source_id`, `record_key`), `run_subject` (`run_ref`, `type`,
  `key`, `url`), `run_expectation` (`run_ref`, `expectation_id`,
  `source`, `statement_digest`, `statement`, `authority`,
  `UNIQUE (run_ref, expectation_id)`), `observation` (`run_ref` nullable,
  `target_type`, `target_source_id`, `target_key`, `ordinal`, `name`,
  `value_type`, `value_bool`, `value_num`, `value_text`, `authority`, `observed_at`,
  `final`, `expectation_id`, `state`, `evidence_json`, `attributes_json`).
  Observation targets are strings, not foreign keys, so an observation
  can precede or outlive the run row.
- `relational/runs.py` — `upsert_run(db, run) -> int` (replaces a run's
  agents, subjects, expectations and run-owned observations wholesale,
  so stored facts always equal the source's), `load_run(db, run_ref or
  (source_id, run_key)) -> Run` (session slots resolved against
  `copilot_session` at read time), `add_observation(db, observation) ->
  int`, `observations_for(db, target, name=None)`,
  `delete_observations(db, target, name)`.
- `scripts/session_analytics/sources/__init__.py`,
  `sources/auto_build.py` with `auto_build_run_key(feature_id,
  attempt_id)` and `SOURCE_AUTO_BUILD` use (the source class arrives in
  phase 6).
- `scripts/session_analytics/tests/test_record_runs.py`.

Changed:
- `ingest/pipeline.py` — `Run` items → `runs.upsert_run`;
  `records_skipped` now counts only unknown item types.
- `api/auto_build.py` — `_verdict_rows`, `set_verdict`, `clear_verdict`
  read and write `change.verdict` observations (target
  `EntityRef("run", "auto-build", auto_build_run_key(feature_id, key))`,
  `value` the verdict, `authority` human, `observed_at` the stamp,
  attributes `note`, `attempt_id`, `feature_id`); one current verdict per
  run (delete then insert). The returned dicts are unchanged;
  `verdicts_without_ledger` counts observations whose `attempt_id` no
  ledger carries.
- `relational/db.py` — `_DDL_FILES` += 016, −009; 15's comment extended.
- Deleted: `config_data/ddl/postgres/009_auto_build_verdict.sql`.
- `constants.py` — remove `TBL_AUTO_BUILD_VERDICT`; add `TBL_RUN`,
  `TBL_RUN_AGENT`, `TBL_RUN_SUBJECT`, `TBL_RUN_EXPECTATION`,
  `TBL_OBSERVATION`, `OBS_CHANGE_VERDICT = "change.verdict"`,
  `OBS_CHANGE_MERGED = "change.merged"`, `SOURCE_AUTO_BUILD = "auto-build"`,
  `SOURCE_BENCHMARK = "benchmark"`, `DEDICATED_RUN_SOURCES`.
- Tests: `tests/test_auto_build_runs.py` (3 table references) move to
  the observation reads; payload assertions stay.

### Phase 6 — the auto-build ledger source (FR-18) · ~1,600

New:
- `sources/auto_build.py` — `AutoBuildLedgerSource` (`source_id`
  `auto-build`, every capability `None`, `contract_version`
  `CONTRACT_VERSION`): `discover(root)` → one `RecordRef` per ledger
  directory under `root/<C.AUTO_BUILD_SUBDIRS>` (root `None` → configured
  `auto_build.ledger_root`); `load(ref)` → `[Run]` built from
  `expectations.read_ledger` / `results_for` / `run_fingerprint` /
  `contract_fingerprint` (D19 mapping); unreadable ledgers raise a typed
  `LedgerSkipped(reason)` the caller turns into today's `SkipReason`.
- `scripts/session_analytics/tests/test_auto_build_source.py`.

Changed:
- `expectations.py` — `ingest_runs(db, ledger_root, project_dir=...)`
  iterates the source; keeps the fingerprint-collision refusal (an
  existing `run` with the same `(source_id, run_key)` and a different
  `run_fingerprint` attribute is reported and skipped), the
  "all statements already recovered → skip recovery" shortcut and the
  never-demote rule, now reading `run_expectation`; fills
  `Expectation.statement` with `recover_statements`/`accept_statement`
  before `runs.upsert_run`. `list_runs`, `_expectations_for_run`,
  `_sessions_for_run` read the FR-16 tables and return the 042aab1 keys:
  `statement_source` = `recovered` when a statement is stored else
  `unavailable`; per-result fields from the observation (`kind` from the
  name `verifier.<kind>`, `green` the value, `waived`, `detail`,
  `evidence`, `log_path`, ordinal from attributes); `phase_num` from the
  slot role `phase-<n>`; `session_ref` resolved at read; `IngestStats`
  counters keep their names and meaning. `normalize_state`, `roll_up`
  and `summarize` stay.
- `relational/db.py` — `_DDL_FILES` −011; 15's comment extended.
- Deleted: `config_data/ddl/postgres/011_expectation.sql`.
- `constants.py` — remove `TBL_EXPECTATION_RUN`, `TBL_EXPECTATION`,
  `TBL_EXPECTATION_RESULT`, `TBL_EXPECTATION_SESSION`.
- `_register.py` — `register_source(SOURCE_AUTO_BUILD, AutoBuildLedgerSource)`.
- `tests/test_contract_sources.py` `TestBuiltinSourcesConform` — a
  ledger fixture for `auto-build` (built in a temp dir, as
  `test_expectations.py` builds ledgers).
- Tests: `tests/test_expectations.py` (27 table references) — rewrite
  the table-level assertions against the new tables; keep every
  `list_runs`/`IngestStats` assertion as the shape contract.

### Phase 7 — benchmark source, feedback, judge view (FR-19..FR-21) · ~1,800

New:
- `sources/benchmark.py` — `BenchmarkRunSource` (`source_id`
  `benchmark`, capabilities all `None`): `discover(root)` over
  `run-record.json` files (reusing `correlate.iter_run_records` parsing),
  `load(ref)` → `[run_from_record(record)]`; `run_from_record(RunRecord)
  -> Run`: `run_key` = the resolved attempt dir, `workflow` = the score's
  `benchmark_id` or `"benchmark"`, `job_type` `"benchmark"`, `outcome` =
  `score.result` verbatim, subject `Subject("benchmark_task", task_id)`,
  one `AgentSlot` (`EntityRef("agent_record", backend copilot,
  session_id)`, role = `backend_id`) when a session id exists, and one
  `Observation` (authority `pipeline`, target the run) per non-missing
  score field: `check.tests`, `check.lint`, `check.typecheck`,
  `benchmark.elapsed_seconds`, `change.files_changed`,
  `change.lines_added`, `change.lines_removed`; `run_id` and `attempt`
  in attributes.
- `judge/evaluations.py` — `judge_evaluations(db, session_ref)` (D29
  mapping).
- Tests: `tests/test_benchmark_source.py`, `tests/test_contract_feedback.py`,
  `tests/test_contract_evaluations.py` (`TestJudgeAsEvaluation` only in
  this phase).

Changed:
- `correlate.py` `run()` — per record with a parsed score:
  `runs.upsert_run(db, run_from_record(record))` beside the unchanged
  `upsert_benchmark_result` (D17); `correlate_links` stays pure.
- `config_data/ddl/postgres/010_feedback.sql` — `session_ref` nullable;
  `target_type VARCHAR(20)`, `target_source_id VARCHAR(120)`,
  `target_key VARCHAR(400)`; `CHECK (session_ref IS NOT NULL OR
  target_type IS NOT NULL)`; index on `(target_type, target_source_id,
  target_key)`.
- `relational/db.py` — `_REQUIRED_COLUMNS` += `("feedback",
  "target_type")`; 15's comment extended.
- `feedback.py` — `add_feedback_record(db, feedback)`,
  `list_feedback_for(db, target)`, `to_contract(row)` (D27 mapping).
  `add_feedback`, `list_feedback`, `current_feedback` and their callers
  in `api/server.py` and `mcp/` are untouched; a legacy query that
  selects by `session_ref` must not start returning entity rows of other
  sessions (they have `session_ref` NULL or their own session).
- `export.py` — the `feedback` export keeps its column list (verify).
- `_register.py` — `register_source(SOURCE_BENCHMARK, BenchmarkRunSource)`.
- `TestBuiltinSourcesConform` — a temp runs-root fixture for `benchmark`.

### Phase 8 — evaluators and the evaluation store (FR-22..FR-24) · ~2,000

New:
- `agentic_records/builtin/__init__.py` — `BUILTIN_EVALUATORS`,
  `BUILTIN_PROJECTORS`, `BUILTIN_SINKS` (id → factory) and
  `register_builtins()` (explicit; never entry points, D13).
- `agentic_records/builtin/evaluators.py` — `HeadlessTrajectory`,
  `HeadlessEfficiency`, `RunExpectations` (D25 definitions).
- `agentic_records/builtin/evaluator-defaults.json` —
  `{"headless.efficiency": {"idle_wait_seconds": 60}}` (overridable
  through `ctx["config"]`).
- `config_data/ddl/postgres/017_evaluation.sql` — `evaluation`
  (`evaluator_id`, `evaluator_version`, `kind`, `target_type`,
  `target_source_id`, `target_key`, `status`, `metrics_json`,
  `findings_json`, `rubric_id`, `rubric_digest`, `judge_model`,
  `inputs_seen_json`, `created_at`, `UNIQUE (evaluator_id, target_type,
  target_source_id, target_key)`).
- `relational/evaluations.py` — `upsert_evaluation`, `list_evaluations`.
- `session_analytics/evaluate.py` — `evaluate_store(dsn, *, session=None,
  run=None) -> list[Evaluation]` (loads via `records.load_agent_record`
  and `runs.load_run`, applies `run_evaluator` for each registered
  evaluator whose `applies_to` is true, upserts, appends
  `judge_evaluations`).
- Tests: `packages/agentic-records/tests/test_ar_evaluators.py`;
  `tests/test_contract_evaluations.py` gains `TestEvaluationStore`,
  `TestEvaluateCommand`.

Changed:
- `agentic_records/protocols.py` — `run_evaluator()`.
- `cli.py` — `evaluate` sub-command (`--db/--dsn`, `--session`, `--run`,
  `--out`; stdout when no `--out`).
- `relational/db.py` — `_DDL_FILES` += 017; comment.
- `_register.py` — `agentic_records.builtin.register_builtins()`.
- `constants.py` — `TBL_EVALUATION`.

### Phase 9 — event log (FR-25, FR-26) · ~1,300

New:
- `agentic_records/builtin/projector.py` — `DefaultProjector`,
  `activity_for_step(step)`, `activity_for_observation(name)`,
  `default_process_definitions()`, `select_process(events, definition)`
  (D26a event rules).
- `agentic_records/builtin/ocel.py` — `Ocel2JsonSink(path=None)` (`sink_id`
  `ocel2-json`; `write` uses `self.path`, else `provenance["path"]`); `write`
  returns `{"events_written", "events_without_time", "objects_written",
  "path"}`; provenance written under a top-level `"x-provenance"` key.
- `session_analytics/eventlog.py` — `export_eventlog(dsn, out, process=None)`
  applying export's #487 per-project floor (find the helper by grepping
  `outbound_mode` / `current_mode` in `export.py` and `ingest/redaction.py`;
  reuse it, do not re-implement).
- Tests: `packages/agentic-records/tests/test_ar_projector.py`,
  `scripts/session_analytics/tests/test_eventlog.py`.

Changed:
- `agentic_records/vocab/activities.json` — completed to cover what the
  projector emits; `vocab/__init__.py` lookup helpers.
- `builtin/__init__.py` — projector and sink registered.
- `cli.py` — `eventlog` sub-command (`--db/--dsn`, `--out` required,
  `--process`).

### Phase 10 — the Kiro source, docs, CI check (FR-27..FR-29) · ~1,600

New:
- `scripts/session_analytics/adapters/kiro_stream_json.py` —
  `KiroStreamJsonSource` (D26 mapping); `register()`.
- `scripts/session_analytics/tests/fixtures/kiro_stream_json/run-1/events.jsonl`
  — a byte-for-byte copy of the capture.
- `scripts/session_analytics/tests/test_adapter_kiro_stream_json.py`.
- `packages/agentic-records/README.md`.
- `scripts/session_analytics/tests/test_contract_docs.py`.

Changed:
- `agentic_records/vocab/tool-names.json` — `"execute": "bash"`.
- `config_data/defaults.json` — `sources."kiro-stream-json": null`;
  regenerate `docs/configuration-reference.md` with
  `bash scripts/generate-config-reference.sh`.
- `constants.py` — `SOURCE_KIRO_STREAM_JSON = "kiro-stream-json"`.
- `_register.py` — register the Kiro source; replace the comment "Kiro is
  NOT an adapter here — Kiro ingestion is already handled by the
  upstream kiro-analyzer" with the current truth (a generic stream-json
  source ships here; harness-specific Kiro sources stay in the consumer).
- `TestBuiltinSourcesConform` — the Kiro fixture.
- `scripts/session_analytics/README.md` — new section "Record contract
  (agentic-records, #583)" (what moved, the eight rules in one line each,
  the recreate note, the Studio rule, sources and capabilities,
  `evaluate`, `eventlog`, the Kiro root setting); the Commands list; the
  Expectations, Auto-build runs, Correlate, Feedback and Session threads
  sections where they name removed tables or `exposes_turn_identity`.
- `CHANGELOG.md` `[Unreleased]` → `### Added` entry (and a
  `### Changed` line for the store recreate).
- `docs/repo-structure.md` — a `packages/` entry with
  `agentic-records/`.

## Decisions

Owner-delegated (recorded, not reopened):

- **D1 Scope.** The whole issue in one unattended run and one pull
  request that closes #583; the seven slices are phases (slices 1 and 4
  are each split in two, and the docs ride with slice 7). Nothing in the
  gap table, the transition table, "first sources and evaluators" or the
  two defects is deferred. Where the issue is ambiguous the smallest
  reading that satisfies its words is chosen and written down below.
- **D2 Green-field store.** Schema changes bump `_SCHEMA_VERSION` with
  the per-version comment; an existing store is recreated and re-ingested
  (`--full`); no migration code, no shim. The README says so (FR-29).
  Tests use temp stores only.
- **D3 No release.** No tag, no publish, no harness version bump.
  Installability is proven offline by FR-1's wheel build and venv
  install (D11a).
- **D4 No Studio change.** The Studio rule (spec, Key Entities) keeps
  every page working; no FR is `visual` or `runtime_conformance`.
- **D5 Standard library only**, `requires-python >= 3.11`. Schema checks
  use a stdlib checker in the tests; no FR verifier depends on
  `jsonschema`.
- **D6 Data, not code.** Vocabularies, evaluator thresholds and source
  defaults are JSON; closed string sets are named constants defined once.
- **D7 Import path** — resolved as D11.
- **D8 Kiro from the capture only.** Unknowns are `None`; credits stay
  credits.
- **D9 Out-of-tree sources** register via entry points; FR-10 proves it.
- **D10** No OpenTelemetry, no MLflow.

Added by this plan:

- **D11 How SA imports `agentic_records` (D7).** `scripts/session_analytics/__init__.py`
  appends `<repo>/packages/agentic-records` to `sys.path` when
  `importlib.util.find_spec("agentic_records")` is `None` and that
  directory exists (`Path(__file__).resolve().parents[2]`). Every runtime
  entry point imports `session_analytics` first, so all are covered with
  no further change: the wrapper `scripts/session-analytics` (`python -m
  session_analytics`), `session-analytics serve` (API in-process, the
  Studio talks to it over HTTP), `session-analytics mcp`,
  `tests/test-release-readiness.sh` (`PYTHONPATH=scripts:.`), and the
  subprocess in `tests/test_threads.py` (~l.2033). An installed
  `agentic-records` takes precedence (no insert). Test runners that
  import `agentic_records` directly put the package on `PYTHONPATH`: the
  driver's command already does; CI's SA unittest step and the README
  Tests block change to `scripts:packages/agentic-records:.` (phase 1).
  **The driver's test command needs no change.** Rejected: a symlink
  under `scripts/` (a second import path for one module) and
  wrapper-only changes (miss every `-m session_analytics` caller).
  - **D11a Installability check** (verified on this host by the
    orchestrator, 2026-12-07). A fresh `python3.11 -m venv` has pip
    22.3.1 and setuptools 65.5.0 but no `wheel`, so installing from
    source inside it fails (`invalid command 'bdist_wheel'`).
    `test_ar_install.py::TestOfflineInstall` therefore (a) copies the
    package to a temp dir and builds a wheel with the RUNNING
    interpreter: `sys.executable -m pip wheel --no-index --no-deps
    --no-build-isolation -w <tmp>/wheels <tmp copy>` (the copy, not the
    repository, receives `build/` and `*.egg-info`, which `.gitignore`
    does not cover); (b) creates a fresh venv with `sys.executable -m
    venv <tmp>/venv` and runs `<venv>/bin/python -m pip install
    --no-index --no-deps <tmp>/wheels/*.whl`; (c) runs `<venv>/bin/python
    -I -c ...` from the temp dir with `PYTHONPATH` removed, importing
    the package and reading its data files. `setuptools` and `wheel` are
    prerequisites of this TEST, not of the package: if either is not
    importable in the running interpreter the test FAILS with a message
    naming the missing module — it never skips, because it is an FR
    verifier. It does not depend on the venv's own setuptools, so it runs
    on any interpreter that has the build tools; the CI
    `agentic-records` job installs them first (`python -m pip install
    setuptools wheel`).
    `TestStdlibOnly` parses every module with `ast` and checks each
    import against `sys.stdlib_module_names`.
- **D12 The transition layer lives in the package.** `compat.py` needs
  the legacy types, and the package cannot import SA, so the five legacy
  dataclasses move into `compat.py` and `session_analytics.contracts`
  re-exports them. Mapping (`from_raw_session`): each `RawTurn` → one
  step (`user` → `prompt`, `assistant` → `message`, any other role →
  `message`), actor `unknown` for user turns and `agent` otherwise;
  `Step.usage` carries the four token counts; `Step.ts` = the turn
  timestamp with basis `observed` when present; per-turn fields with no
  `Step` field (`sequence_num`, `role`, `uuid`, `parent_uuid`,
  `is_sidechain`, `slash_command`, `model`, `content_length`) go into
  attributes under `compat.`-prefixed constant keys. Each `RawToolCall`
  → a `tool_call` step (`parent_seq` = its turn's step, `call_id` =
  `tool_use_id`, `input` = `input_obj`, `compat.sequence_num`, no `ts`,
  basis `order_only`) and, when `result_is_error` or `result_text` is not
  `None`, a `tool_result` step (`parent_seq` = the call, `is_error`,
  `output`, `ts` = `result_timestamp` with basis `observed`, else none
  and `order_only`). Steps without a timestamp are never given one. `RawSession.metadata`
  goes whole into `attributes["compat.metadata_json"]` (JSON) because it
  may hold lists and dicts; `agent_profile` → `agent`; `phase` →
  `compat.phase`; `project_path` → `project`; `source_files` as strings.
  `to_raw_session` inverts all of it; for a record with no `compat.`
  attributes (a native source) it builds turns with `group_turns`
  (Studio rule), sequence numbers from 0, tool sequence numbers per turn
  from 0, and metadata from the record's non-`compat.` scalar attributes.
- **D13 Built-ins live in the package.** The three evaluators, the
  default projector and the OCEL sink depend only on records and the
  vocabulary, and the first external consumer needs them, so they ship
  in `agentic_records/builtin/`. They are registered explicitly
  (`register_builtins()`, called by SA's `_register.py`), never through
  the package's own entry points: an installed package plus explicit
  registration would otherwise collide on every id. Sources stay in SA:
  Claude Code, Aider, Pi and Kiro under `adapters/`, auto-build and
  benchmark under `session_analytics/sources/`.
- **D14 Schemas.** Seven files, one per record that crosses a boundary
  on its own; everything nested is under `$defs`. `additionalProperties:
  true` and `from_dict` ignoring unknown keys follow the versioning rule
  (a minor version only adds optional fields, so a 0.1 reader must
  accept a 0.2 document). `Optional` fields are typed `[<type>, "null"]`.
- **D15 `LogEvent.ts` is optional** (spec deviation 1). The OCEL sink
  leaves timeless events out and counts them, which is the issue's
  "leaves it out of duration figures and counts it".
- **D16 The contract defines no storage; SA keeps its tables.** The
  `copilot_*` tables keep backing every page. The step model is stored
  beside them (`agent_record`, `agent_step`); the Studio rule decides
  what becomes a turn.
- **D17 Runs replace the auto-build tables; `benchmark_result` stays as a
  projection.** `expectation_*` are read and written only by
  `expectations.py`, and `auto_build_verdict` only by `api/auto_build.py`,
  so both move onto the run tables outright (FR-17, FR-18).
  `benchmark_result` is read by `api/dashboard.py`, `predict.py`,
  `pipeline_jobs.py`, `export.py` (the public `benchmark_results` export
  table) and `correlate.py`; the benchmark `Run` is now the record
  `correlate` produces and stores, and `benchmark_result` is still
  written from the same parsed score in the same transaction so those
  readers and the export format are unchanged. (Confirmed as D34.)
- **D18 One schema version.** Version 15 covers the whole feature, with
  one comment block extended by each phase; intermediate stores exist
  only in tests. Refusal of a pre-15 store comes from the
  `copilot_tool_result.is_error` nullability check (phase 4) and
  `feedback.target_type` in `_REQUIRED_COLUMNS` (phase 7).
- **D19 Auto-build run identity and mapping.** `run_key =
  "<feature_id>:<attempt_id>"` keeps today's uniqueness (`expectation_run`
  is unique on the pair); `auto_build_run_key()` is the one place it is
  built, used by the source and `api/auto_build.py`. `workflow`
  `auto-build`; `outcome` = ledger outcome verbatim; attributes
  `feature_id`, `attempt_id`, `status`, `run_fingerprint`,
  `contract_fingerprint`, `branch_base_ref`, `ledger_path`,
  `ledger_root`, `evaluated_at`; subject `Subject("task", feature_id)`;
  expectations `Expectation(id=fr, source="spec",
  statement_digest=statement_sha, statement=None, authority=human)` (SA
  fills `statement` after hash-verified recovery); per verifier result
  `Observation(target=run ref, name="verifier.<kind>", value=green,
  authority=pipeline, expectation_id=fr, state=ExpectationState(normalize_state(...)),
  evidence=ArtifactRef(kind="log", path=log_path) when present,
  attributes ordinal/verifier/waived/detail/evidence)`; per recorded
  session `AgentSlot(EntityRef("agent_record", "claude-code", sid),
  role="phase-<n>" or None, seq=ordinal)`. A result the ledger marks
  waived is carried as `ExpectationState.WAIVED`, the state the contract
  defines for it; every other result takes `normalize_state`'s value.
  `list_runs` reads a stored `waived` back as `unknown` beside
  `waived: true`, its 042aab1 value, so its output does not change (D37).
- **D20 Exit status, start time and duration live in `agent_step`.**
  `copilot_tool_result` gains only the nullable `is_error`; adding
  columns would change no page and would need back-filling from steps.
- **D21 Unreported outcome.** `status` `completed` (constant
  `STATUS_COMPLETED`); `to_raw_session` emits `result_text=""` for a
  result step without output so the row is written; `output_length` 0.
- **D22 Which sources `ingest` drives.** Every registered source except
  `C.DEDICATED_RUN_SOURCES = (auto-build, benchmark)`, which the
  `expectations` and `correlate` commands drive with their own roots and
  rules. Entry-point sources are therefore listed and ingested.
- **D23 Entry points.** An entry point loads to a zero-argument factory;
  its name is the registry id; `get_source` raises if the instance's
  `source_id` differs. An import or load failure is logged at warning and
  recorded in `registry.entry_point_errors()`; a duplicate id raises
  `DuplicateRegistrationError` (the issue: "A duplicate id raises").
  Tests that create a dist-info call `importlib.invalidate_caches()`.
- **D24 Redaction of steps (rule 7).** Before the first write:
  `prompt`/`human_input`/`message`/`thought` text → `redact_text`; other
  step text (permission questions, errors) → `redact_result`; `input` →
  the full JSON under `none`, else `redact_tool_input`; `output` →
  `redact_result`; string attribute values → `redact_text`. `compat.`
  attributes are not stored in `agent_record` (their content is already
  in `copilot_session`/`copilot_session_metadata`).
  `redaction.capabilities_after(caps, mode)`: `none` → unchanged; `code`
  → `tool_input`, `tool_output` `False`; `metadata-only` → those plus
  `prompt`, `thinking` `False`; any unknown mode → as `metadata-only`
  (fail closed, as `stricter_mode` does).
- **D25 Evaluators.** All run over records as stored (post-redaction),
  so under the default `code` mode `headless.trajectory` is
  `not_measurable` — rules 2 and 7 together, stated in the README.
  `headless.trajectory` (kind `facts`, requires `{tool_input}`, applies to
  an `AgentRecord` with a `tool_call` step): `repeated_commands` = calls
  whose (canonical tool, canonical-JSON input) repeats an earlier call;
  `edit_churn` = `file_write`/`file_edit` calls on a path (input key
  `path` or `file_path`) already written in the record; `failures_observed`
  = results with `is_error` True or a non-zero `exit_status`, measured
  `lower_bound` with a reason when any result has both `None`; findings
  `REPEATED_COMMAND`, `EDIT_CHURN`, `TOOL_FAILURE` with step evidence.
  `headless.efficiency` (kind `facts`, requires `{timestamps}`): gaps
  between consecutive stamped (`observed`/`runner`) steps over
  `idle_wait_seconds` → `idle_waits` (count) and `idle_wait_seconds_total`;
  `time_ms.<step_type>` from `duration_ms` or the gap to the next stamped
  step; `cost.<step_type>` per `cost_unit` (unit in `Metric.unit`, never
  summed across units); `steps_without_time`. `run.expectations` (kind
  `outcome`, requires `frozenset()`, applies to a `Run` with
  expectations): `expectation.<id>.state` and the counts and `rate` of
  FR-23. Each evaluator has `version` `CONTRACT_VERSION`.
- **D26 Kiro mapping (from the capture).** `source_id`
  `kiro-stream-json`; discovery under the configured root only (default
  `null` → nothing): `*.jsonl` files whose first object has `type`
  `runStarted`, grouped by `data.sessionId` (first seen), files of one
  session loaded in path order. Steps in file order, `seq` from 0:
  `runStarted` → lifecycle (attributes payload schema, protocol version;
  `engine` → record); `sessionUpdate` kinds: `tool_call` → `tool_call`
  (`call_id` `toolCallId`, `tool_name_raw` = ACP `kind`, `input` =
  `rawInput`, attribute `title`); `tool_call_update` with `completed` or
  `failed` → `tool_result` (`parent_seq` the call, output =
  `rawOutput.output`, else `rawOutput.message`, else the first text
  content; `exit_status` = `rawOutput.exitCode`; `is_error` per spec;
  attribute `status` verbatim), other statuses ignored;
  `agent_message_chunk` → merged `message` (actor `agent`);
  `session_info_update` with `_meta.kiro.kind`: `turn_start`/`turn_end` →
  lifecycle with `ts` = `timestamp`, basis `observed` (attributes
  `turn_id`, `execution_id`, `stop_reason`); `turn_completion` →
  lifecycle (`duration_ms` = `elapsedTime`, attributes `status`,
  `used_tools` comma-joined); `focus_update` with a `status` → lifecycle
  (attribute `status`), with a `title` → `attributes["kiro.title"]`
  (last); `pending_interaction` → permission (actor `agent`, `call_id`,
  text = `question`, attributes `interaction_type`, `kiro_tool_id`);
  `interaction_resolved` → permission (actor `unknown`, attributes
  `outcome`, `selected_option`); `user_message_id_assigned`,
  `context_usage`, `session_usage` ignored (the last duplicates
  `metadata`); `available_commands_update`, `config_option_update` →
  attributes `kiro.mode`, `kiro.model_option` from the `currentValue`s;
  `metadata` → a `usage` step and `record.usage` (`cost` = the summed
  `meteringUsage[].value`, `cost_unit` = their common `unitPlural`);
  `sandboxStatus` → `attributes["kiro.sandbox_status"]`; `runFinished` →
  lifecycle; `status`, `stop_reason` verbatim. Unknown event types and
  kinds are counted in `kiro.unrecognized_events`; non-object or
  unparseable lines in `kiro.skipped_lines`. `project` = the first
  `consent.workspaceRoot` seen, else `None`; `model` `None`; `started_at`
  / `ended_at` = first / last observed timestamp; `kind`, `kind_basis`
  and `driver` per D31.
  - **D26a Event rules.** Event ids `"<source_id>:<native_id>#<seq>"`
    and `"<source_id>:<run_key>@obs<ordinal>"`; object ids
    `"agent_record:<source_id>:<native_id>"`, `"run:<source_id>:<run_key>"`,
    `"subject:<type>:<key>"`; event attributes: canonical tool name,
    `is_error`, `exit_status`, native status — never step text, input
    or output.
- **D27 Feedback mapping.** An `agent_record` target becomes a legacy
  session row (so the Studio shows it); every other target type is stored
  with the target columns, `session_ref` set for a `step` target (the
  step's session) and NULL otherwise. Supersession requires the same
  target and name. `Feedback.source_id` is required by SA's existing
  rule (an `InvalidFeedbackError` when `None`). `to_contract` maps legacy
  rows to `agent_record` / `step` targets (turn and tool rows → the step
  whose `turn_seq`/tool position matches).
- **D28 Test conventions.** Package tests are `tests/test_ar_*.py` with no
  `__init__.py` (no clash with SA's `session_analytics.tests` or the
  repository's `tests/`); every test is `unittest`-discoverable and runs
  under pytest. Tests write only under `tempfile` directories, never in
  the repository, never under the user's home. Verifiers set
  `PYTHONDONTWRITEBYTECODE=1` and `-p no:cacheprovider` so a verifier
  run leaves the tree unchanged.
- **D29 Judge view mapping.** `heuristic_label` → `Evaluation(evaluator_id=
  "judge:<judge_id>", evaluator_version=<rubric_name>, kind="judge",
  target=step ref of the turn, status completed|failed by parse_status,
  metrics one per non-null label (bool/str/int values), rubric_id=
  rubric_name, judge_model, created_at)`; `session_analysis` →
  `Evaluation(evaluator_id="judge:<judge_id>", evaluator_version=
  <prompt_version>, kind="judge", target=agent_record ref,
  rubric_id="<kind>:<prompt_version>", inputs_seen transcript_source,
  transcript_chars, truncated, mode when stored)`; no result text copied.
- **D30 Capture facts.** Tests follow the capture: its four `execute`
  results carry exit codes 0, 0, 0, 1 (lines 28, 38, 57, 67).

Resolved by the orchestrator on 2026-12-07 (owner-delegated), formerly
OD1–OD6:

- **D31 Kiro `kind` and `driver`.** `kind = Kind.HEADLESS`, `kind_basis =
  "stream-json output implies --no-interactive (kiro-cli 3.8.1, chat
  --help)"`, `driver = Driver.UNKNOWN`. Evidence: `kiro-cli chat --help`
  on this host says of `--output-format` "stream-json implies
  --no-interactive", so a stream-json event file exists only from a
  non-interactive start; who supplied the prompt is not in the events.
  Pinned by FR-27.
- **D32 `lineage_support` for `turn_identity=None`** is `unsupported`;
  detection does not run, and the Studio already renders `unsupported`
  as a state of its own (`studio/lib/lineageView.ts:93`).
- **D33 Rule 8 scope.** `run_evaluator` enforces rule 8 for every contract
  evaluator. SA's legacy judge KPI pass (`judge/kpis.py`) is not a
  contract `Evaluator` and is untouched; the package README and the
  CHANGELOG entry state this limit plainly.
- **D34 `benchmark_result`** stays as a projection written from the same
  parsed score beside the benchmark `Run` (D17).
- **D35 Kiro `tool_name_raw`** is the ACP `kind` (`read`, `execute`,
  `edit`) carried on every `tool_call` event, not the positional
  `usedTools` names.
- **D36 Kiro discovery** reads only the configured root
  (`sources."kiro-stream-json"`, default `null`): stream-json goes to a
  file of the caller's choosing and has no standard location.

## Capabilities table

`T` True, `F` False, `–` None (unknown). Built-in values the builder
derives from each adapter's code; a value the code does not establish is
`None`. Claude Code and Aider/Pi `turn_identity` are fixed by FR-11, Kiro
by FR-27.

| field | claude-code | aider | pi | kiro-stream-json | auto-build, benchmark |
|---|---|---|---|---|---|
| human_turns | T | T | F | – | – |
| prompt | T | T | F | – | – |
| tool_input | T | F | F | T | – |
| tool_output | T | F | F | T | – |
| tool_exit_status | F | F | F | T | – |
| tool_duration | – | F | F | – | – |
| thinking | F | F | F | – | – |
| tokens | T | – | F | – | – |
| cost | F | – | T | T | – |
| timestamps | T | – | T | T | – |
| turn_identity | T | F | F | – | – |
| delegation | T | F | T | – | – |

Pi's `False` values are its documented `ABSENT_FIELDS`; Claude Code's
`thinking=False` and `tool_exit_status=False` describe what the adapter
emits (no thinking blocks, an `is_error` flag but no exit code). If the
Aider adapter's code shows a value, use it; otherwise leave `None`.

## Requirement → verifier → phase

Admission (`scripts/validate-spec.sh` `admission_target_ok`) refuses a
deterministic verifier whose path-shaped arguments do not already exist,
so every FR's verifier in `verification.yaml` is exactly:

```
python3.11 specs/agentic-records/verify/fr_check.py FR-N
```

`fr_check.py` and `verify/fr_map.json` (written by the orchestrator from
the table below; builders never edit anything under `specs/`, including
the checker) require every mapped test file to exist and every mapped
class to exist with at least one `test_` method, then run pytest on the
node ids as

```
env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q <node ids>
```

and fail on any failure, error, skip, or zero tests run. The checker
accepts several FR ids at once. For FR-3 it also computes parity itself:
it executes the origin snapshot's "Records (`model.py`, draft 0.1)" code
block and compares, for every enum and dataclass, member names and
values, field names, field order, annotation text and defaults against
`agentic_records.model`. So `model.py` keeps `from __future__ import
annotations` and writes every annotation exactly as the origin does
(`Optional[str]`, `tuple[Step, ...]`, `Mapping[str, Value]`, ...); the
only accepted difference is `LogEvent.ts`, which keeps its position
(third, after `activity`) with the line `ts: Optional[str]` and no
default.

**A test class named below must be written under exactly that file path
and class name.** The table is the source of `fr_map.json`.

`P` = `packages/agentic-records/tests`, `S` = `scripts/session_analytics/tests`.

| FR | node ids | phase |
|---|---|---|
| FR-1 | `P/test_ar_install.py::TestOfflineInstall P/test_ar_install.py::TestStdlibOnly P/test_ar_install.py::TestPyproject` | 1 |
| FR-2 | `P/test_ar_schemas.py::TestContractVersion` | 1 |
| FR-3 | `P/test_ar_model.py::TestModelMatchesOrigin P/test_ar_model.py::TestSerialization P/test_ar_model.py::TestNoneIsNotZero` | 1 |
| FR-4 | `P/test_ar_schemas.py::TestSchemaParity P/test_ar_schemas.py::TestSchemaSamples` | 1 (samples 2) |
| FR-5 | `P/test_ar_protocols.py::TestProtocols S/test_contract_protocols.py::TestJudgesSatisfyContract` | 1 |
| FR-6 | `P/test_ar_vocab.py::TestToolNames P/test_ar_vocab.py::TestActivitiesData S/test_contract_vocab.py::TestNormalizeReadsVocab` | 1 |
| FR-7 | `P/test_ar_compat.py::TestLegacyTypes P/test_ar_compat.py::TestHarnessMapping P/test_ar_compat.py::TestRoundTripSynthetic S/test_contract_compat.py::TestAdapterRoundTrip` | 2 |
| FR-8 | `P/test_ar_testing.py::TestConformanceKit S/test_contract_sources.py::TestBuiltinSourcesConform` | 2, 3 |
| FR-9 | `P/test_ar_registry.py::TestRegistry P/test_ar_registry.py::TestListSources S/test_contract_sources.py::TestRegistryDelegation S/test_contract_sources.py::TestListCommand` | 3 |
| FR-10 | `P/test_ar_registry.py::TestEntryPoints S/test_contract_sources.py::TestOutOfTreeSource` | 3 |
| FR-11 | `S/test_contract_sources.py::TestCapabilitiesDeclared S/test_contract_sources.py::TestNoExposesTurnIdentity S/test_lineage_gate.py::TestLineageSupport` | 3 |
| FR-12 | `S/test_lineage_gate.py::TestLineageGate S/test_lineage_gate.py::TestNonObjectLines` | 3 |
| FR-13 | `S/test_agent_steps.py::TestStepStore S/test_agent_steps.py::TestStudioRule S/test_agent_steps.py::TestSchemaVersion15` | 4 |
| FR-14 | `S/test_agent_steps.py::TestUnreportedOutcome S/test_agent_steps.py::TestToolResultFields` | 4 |
| FR-15 | `S/test_agent_steps.py::TestRedactedSteps S/test_agent_steps.py::TestCapabilitiesAfterRedaction` | 4 |
| FR-16 | `S/test_record_runs.py::TestRunStore S/test_record_runs.py::TestObservationAfterRun S/test_record_runs.py::TestPipelineStoresRuns` | 5 |
| FR-17 | `S/test_record_runs.py::TestVerdictObservation S/test_auto_build_runs.py` | 5 |
| FR-18 | `S/test_auto_build_source.py::TestAutoBuildLedgerSource S/test_auto_build_source.py::TestLegacyExpectationTablesGone S/test_expectations.py` | 6 |
| FR-19 | `S/test_benchmark_source.py::TestBenchmarkRunSource S/test_benchmark_source.py::TestCorrelateStoresRuns S/test_correlate.py` | 7 |
| FR-20 | `S/test_contract_feedback.py::TestEntityFeedback S/test_contract_feedback.py::TestLegacyFeedbackUnchanged S/test_feedback.py` | 7 |
| FR-21 | `S/test_contract_evaluations.py::TestJudgeAsEvaluation` | 7 |
| FR-22 | `P/test_ar_evaluators.py::TestRunEvaluatorRules` | 8 |
| FR-23 | `P/test_ar_evaluators.py::TestHeadlessTrajectory P/test_ar_evaluators.py::TestHeadlessEfficiency P/test_ar_evaluators.py::TestRunExpectations` | 8 |
| FR-24 | `S/test_contract_evaluations.py::TestEvaluationStore S/test_contract_evaluations.py::TestEvaluateCommand` | 8 |
| FR-25 | `P/test_ar_projector.py::TestDefaultProjector P/test_ar_projector.py::TestProcessSelection` | 9 |
| FR-26 | `P/test_ar_projector.py::TestOcelSink S/test_eventlog.py::TestEventlogCommand S/test_eventlog.py::TestEventlogPrivacyFloor` | 9 |
| FR-27 | `S/test_adapter_kiro_stream_json.py::TestKiroFixtureIsTheCapture S/test_adapter_kiro_stream_json.py::TestKiroRecord S/test_adapter_kiro_stream_json.py::TestKiroCapabilities S/test_adapter_kiro_stream_json.py::TestKiroRobustness` | 10 |
| FR-28 | `S/test_adapter_kiro_stream_json.py::TestKiroIngest` | 10 |
| FR-29 | `S/test_contract_docs.py::TestContractDocs` | 10 |

Write node ids in `verification.yaml` with the full paths
(`packages/agentic-records/tests/...`, `scripts/session_analytics/tests/...`).

## Test strategy

- **The driver's command** (unchanged, D11) after every phase:
  `env PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests $([ -d packages/agentic-records/tests ] && echo packages/agentic-records/tests) --deselect scripts/session_analytics/tests/test_export.py::TestParquetRoundTrip`.
  Baseline 1561 passed / 6 skipped at 042aab1. Existing tests change only
  where they name removed tables, the moved map or
  `exposes_turn_identity`; their payload assertions are kept as the
  shape contract (FR-17, FR-18, FR-20).
- **CI** runs the SA suite with `python3 -m unittest discover -s
  scripts/session_analytics/tests` (3.12) and the package suite with
  `unittest` on 3.11 (phase 1). New tests are `unittest.TestCase`s.
- **Contract tests** (package): field-for-field parity with the origin
  draft is asserted from a table in `test_ar_model.py` transcribed from
  the origin snapshot (names, order, defaults, enum values); schema
  parity is computed from `dataclasses.fields`, never hand-listed twice.
- **Regression tests for the defects.** Defect 1: a synthetic native
  source (no turn identity) whose source file holds the line `"just a
  string"`, ingested with `assertNoLogs` at WARNING on
  `session_analytics`, and a spy proving `detect_for_session` was not
  called; plus `uuids_from_transcript` over a file with a string line.
  Defect 2: a synthetic record with a completed read (no exit status,
  output present) and a completed write (no output); both get result
  rows with `is_error` NULL.
- **Kiro** tests read the fixture, assert it is byte-identical to the
  capture (sha256 of both files), and pin the counts of FR-27/FR-28.
- **Privacy**: FR-15's canary test and FR-26's ingest-off test; the
  existing `canary.py` suite keeps passing.
- **Final-phase checks** beyond the driver's command:
  `bash tests/test-shared-structure.sh`, `bash scripts/check-doc-accuracy.sh`,
  `bash scripts/generate-config-reference.sh --check`,
  `bash scripts/validate-spec.sh --all`.

## Callers to trace (per phase)

- **Moved tool-name map (P1):** `normalize/tool_names.py` (only reader),
  `config.py:1130` docstring. `normalize()` callers (`relational/store.py`
  `_insert_turn_tree`, and any other `tool_names.normalize` user — grep)
  keep working unchanged.
- **`exposes_turn_identity` (P3):** `contracts.py:168`,
  `adapters/claude_code.py:50`, `adapters/aider.py:54`,
  `adapters/pi.py:61`, `threads.py:1609`, `tests/test_threads.py`
  ~l.2335-2391, README §"Session threads".
- **Registry users (P3):** `ingest/pipeline.py:27,140,163,313,329`,
  `archive.py:35,234,245`, `cli.py:21,473,556,570`, `pipeline_jobs.py:439-444`,
  `quickstart.py:130-135`, `threads.py:1591-1600`, `tests/test_adapter_pi.py:21,144`,
  `tests/test_threads.py:2335-2377`.
- **`HarnessStamp` fields (P2):** `adapters/claude_code.py:207-224`,
  `harness_stamps.py` (ledger file format — unchanged),
  `relational/store.py` (writes `cct_*` columns from `RawSession.harness`
  — unchanged), `api/dashboard.py`, `judge/session_analysis.py`,
  `mcp/server.py`, `mcp/tools.py`, `studio/lib/api.ts`/`harnessView.ts`
  (read the columns — unchanged).
- **`copilot_tool_result.is_error` (P4):** `relational/store.py:381-447`,
  `api/dashboard.py:103`, `mcp/resources.py:56`, `mcp/tools.py:701,1203-1230`,
  `graph/builder.py:173,243,350,388`, `graph/neighbourhood.py:93,168-172`
  (`bool(r[2])` turns NULL into False in the graph neighbourhood payload
  — acceptable: no error), `graph/query.py:82`, `threads.py:1529`,
  `judge/session_analysis.py:243`. All treat NULL as not-an-error.
- **`auto_build_verdict` (P5):** `api/auto_build.py:498-656`,
  `api/server.py:1421-1437` (routes call `set_verdict`/`clear_verdict` —
  unchanged), `cli.py` `runs label|unlabel`, `constants.py:277`,
  `tests/test_auto_build_runs.py`.
- **`expectation_*` (P6):** `expectations.py:519-823` (only reader and
  writer), `api/auto_build.py:586-614` (`exp.list_runs`), `api/server.py`
  `GET /api/expectations`, `mcp/` expectations tool if any (grep
  `list_runs`), `cli.py` `expectations`, `constants.py:411-414`,
  `tests/test_expectations.py`.
- **`benchmark_result` + `correlate` (P7):** `correlate.py:382-440`,
  `relational/store.py:453-520`, `api/dashboard.py:405-432`,
  `export.py:197,261-281`, `predict.py:146-183`, `pipeline_jobs.py:328-457`,
  `tests/test_correlate.py`, `tests/test_predict_and_correlate.py`.
- **`feedback` (P7):** `feedback.py`, `api/server.py` feedback routes,
  `export.py:212`, `mcp/tools.py` (session detail folds feedback),
  `tests/test_feedback.py`, `tests/test_export.py`.
- **`heuristic_label`, `session_analysis` (P7, read only):**
  `judge/runner.py`, `judge/session_analysis.py:835-867`,
  `judge/agreement.py`, `judge/kpis.py`, `correlate_labels.py`,
  `mcp/tools.py:47,481`, `ask/tools.py:572`, `pipeline_jobs.py:364-375`,
  `relational/store.py:298` (`_delete_children`). None changes.
- **DDL list and schema version (P4-P8):** `relational/db.py:86-150,324-332`;
  every new table's rows must be deleted in `_delete_children` when they
  hang off `copilot_session` (`agent_step`), and the Kùzu graph is not
  extended.

## Risks

- **Phase size.** Phases 1 and 8 are near the 2,500-line target. If a
  builder overruns, it finishes the phase's FRs and leaves only optional
  polish; it never pushes a FR into the next phase.
- **Build tools for the install test.** D11a needs `setuptools` and
  `wheel` importable in the interpreter running the tests (this host's
  python3.11 has setuptools 77.0.3 and wheel 0.42.0; CI installs them).
  Without them FR-1's verifier fails by design, naming the missing
  module; the builder never weakens the check into a skip.
- **Rule 8 is not universal in SA** (D33). The legacy judge KPIs are not
  gated on `driver`; gating them would empty today's KPIs for every
  Claude Code session, whose driver is unknown. The package README and
  the CHANGELOG entry say so; a follow-up decides.
- **Hidden readers.** A removed table or moved file read by code the
  grep lists missed; mitigated by the full suite after every phase and
  the caller lists above.
- **Studio shows a result row with `is_error: null`.** The API type
  already allows it (`studio/lib/api.ts:644`); the trace tree may render
  it as "no result yet". Accepted under D4; a follow-up may style it.
- **The activity vocabulary will churn** (issue risk). It is data with a
  version; changing it never changes code.
- **Capabilities becoming a default False** (issue risk). `Capabilities`
  has no defaults; FR-11 and the Capabilities table keep unknowns `None`.
- **Registry reset between tests.** SA tests reset two registries now;
  `unregister_all_for_tests` must reset both or later tests see stale
  sources.
- **Home guard.** A help string spelling the user's harness home in a new
  `.py` file fails `tests/test-shared-structure.sh`; tasks forbid it.

- **D37 `waived` is kept as a state (amended 2026-12-08).** The first
  version of FR-23 rolled a waived observation up as `unknown`, and D19
  mapped a waived verifier to `unknown` at the source. Both lost a state
  `ExpectationState` defines; an outside review of the pushed bundle
  pointed it out while the run was on phase 1. Phases 6 and 8 were not
  built yet. Now: the auto-build source emits `WAIVED` (D19);
  `run.expectations` reports `waived` with the precedence `not_met`,
  `unknown`, `waived`, `met`; `rate` stays met / (met + not_met). Session
  Analytics' own Runs output is unchanged: `list_runs` still shows a
  waived result as `unknown` with `waived: true`.

### Open decisions

None. OD1–OD6 were resolved on 2026-12-07; see D31–D36.
