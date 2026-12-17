---
feature_id: agentic-records
spec_mode: full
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
    dependencies. Session Analytics becomes its first consumer, and any
    other analyzer can depend on it without taking the store, the judge or
    the Studio. It defines records, protocols and rules. It does not define
    storage" (issue #583). The owner: "try to build this without a human
    in-the-loop ... You are allowed to create a worktree, commit, and push,
    BUT NOT MERGE" (2026-12-07). The whole issue — every gap-table row,
    both defects, the eight rules, versioning, the transition table, the
    first sources, evaluators and projector, all seven slices — is one run
    and one pull request.
---

# Spec: agentic-records — an installable record contract for any agent harness

## Summary

Session Analytics (SA) models a session as `RawSession` → `RawTurn` →
`RawToolCall`. Headless CLI runs, CI-hosted multi-agent jobs and this
repository's auto-build loop do not fit that shape. This feature extracts
the package `packages/agentic-records/` (import `agentic_records`,
`CONTRACT_VERSION = "0.1.0"`, standard library only) holding records,
protocols, rules, a registry with entry points, JSON Schemas, data
vocabularies, a transition layer (`compat.py`) and a conformance kit
(`testing.py`). SA becomes its first consumer: its adapters become
`RecordSource`s, it stores steps, runs, observations, feedback on any
entity and evaluations, it ships the first evaluators and an event-log
projection, and it gains a `kiro-stream-json` source. It fixes the two
defects the issue reports.

**Normative references.** The origin snapshot
`specs/agentic-records/origin/2026-12-07-issue-583.md` is part of this
spec. Its sections "Records (`model.py`, draft 0.1)", "Protocols
(`protocols.py`)", "Registration (`registry.py`)", "Rules the contract
states (normative)", "Versioning" and "Transition inside Session
Analytics" are normative field for field: names, field order, types,
defaults and enum values. The only deviations are listed under Key
Entities → Deviations. Read those sections before changing any record.

## User Scenarios

- US1: As the author of another analyzer (kiro-analyzer), I install
  `agentic-records` offline and depend on its records, protocols and
  schemas without importing Session Analytics, its store, judge or Studio.
- US2: As a harness author outside this repository, I ship a
  `RecordSource` in my own package and register it through the
  `agentic_records.sources` entry point; SA lists it with its declared
  capabilities and ingests what it yields, and nobody edits `_register.py`.
- US3: As an SA user ingesting a non-Claude source, no source file is
  parsed as a Claude Code transcript, and no warning is logged because a
  line decodes to a JSON string (defect 1).
- US4: As an SA user ingesting a headless run whose read and write tools
  complete without an exit status, every completed tool call keeps a
  result row whose outcome is stored as unknown, not invented (defect 2).
- US5: As the owner, the auto-build ledger's runs, frozen requirements,
  verifier results and my verdict on a run's pull request are stored as
  `Run`, `Expectation` and `Observation` records, and the Studio's Runs
  page and the CLI show exactly what they showed before.
- US6: As an analyst, I record observations made after a run (CI on the
  change, merged, a finding accepted) and feedback on a run, a step, an
  artifact, a subject or an observation.
- US7: As an analyst, I run `session-analytics evaluate` and get
  `Evaluation` records other tools can read, and an evaluator never
  reports a number for something its inputs cannot measure.
- US8: As a process-mining user, I run `session-analytics eventlog` and
  get an OCEL 2.0 JSON file whose activities come from a data vocabulary.
- US9: As an SA user with `kiro-cli chat --output-format stream-json`
  event files, I configure a root and ingest them; credits stay credits.

## Requirements

### Package, records and versioning

- FR-1: `packages/agentic-records/` is an installable distribution: its `pyproject.toml` declares `name = "agentic-records"`, `requires-python = ">=3.11"`, `dependencies = []` and a `version` equal to `CONTRACT_VERSION`; every module under `agentic_records/` imports only the Python standard library and `agentic_records` itself; and an offline install succeeds — a wheel built from a temporary copy of the package by the running interpreter (`pip wheel --no-index --no-deps --no-build-isolation`, which needs `setuptools` and `wheel` importable there), then installed with `pip install --no-index --no-deps` into a fresh virtual environment — and the installed copy imports `agentic_records` and reads every `vocab/*.json` and `schemas/*.v1.json` file with the repository off `sys.path`.
- FR-2: `CONTRACT_VERSION` (0.1.0 at the first release) is defined once, in `agentic_records/model.py`, and re-exported by `agentic_records/__init__.py`; every schema file in `agentic_records/schemas/` is named `<record>.v1.json` and carries an `"x-contract-version"` equal to it; and a test fails when the pyproject version, `CONTRACT_VERSION` and any schema's `x-contract-version` differ.
- FR-3: `agentic_records/model.py` defines every enum and frozen dataclass of the origin issue's "Records (`model.py`, draft 0.1)" section with the same names, field names, field order, types, defaults and enum values, with exactly the deviations listed under Key Entities → Deviations; `to_dict(record)` and `from_dict(cls, data)` round-trip every record type losslessly, keep `None` distinct from `0`, `0.0`, `False` and `""` (rule 1), raise `ValueError` for a missing required field or an unknown enum value, and ignore unknown keys.
- FR-4: `agentic_records/schemas/` holds one JSON Schema (draft 2020-12) for each of `AgentRecord`, `Run`, `Observation`, `Feedback`, `Evaluation`, `LogEvent` and `ProcessDefinition`, with nested records under `$defs`; for every object schema the `properties` keys equal the dataclass field names, `required` equals the fields without a default, and every enum lists exactly the Python enum's values; and the `to_dict` output of the sample records in `agentic_records.testing` satisfies each schema's type, required and enum constraints under a standard-library checker in the test suite.
- FR-5: `agentic_records/protocols.py` defines the frozen `RecordRef`, the `Loaded` alias and the runtime-checkable protocols `RecordSource`, `Evaluator`, `Projector`, `Sink` and `Judge` as the origin issue's "Protocols (`protocols.py`)" section states, and an instance of each judge that `session_analytics/judge/_register.py` registers is an instance of `agentic_records.protocols.Judge`.
- FR-6: The tool-name map lives only at `agentic_records/vocab/tool-names.json`, holding the `map` entries of `scripts/session_analytics/config_data/tool-name-map.json` at 042aab1 plus only the additions this spec names, and that SA file no longer exists; `session_analytics.normalize.tool_names.normalize` reads the map through `agentic_records.vocab` and returns the same canonical id as before for every mapped name and the lowercased raw name for an unmapped one; and `agentic_records/vocab/activities.json` is data with a top-level `version` equal to `CONTRACT_VERSION` and the `steps`, `observations` and `processes` sections described under Key Entities (rule 6).

### Transition, conformance and registration

- FR-7: `agentic_records/compat.py` holds the transition types `SessionRef`, `RawToolCall`, `RawTurn`, `RawHarnessStamp` and `RawSession`, field for field the 042aab1 definitions in `scripts/session_analytics/contracts.py`, which `session_analytics.contracts` re-exports under their existing names (`RawHarnessStamp` as `HarnessStamp`); `from_raw_session()` and `to_raw_session()` turn the session each of the Claude Code, Aider and Pi adapters loads from a test fixture into an `AgentRecord` and back into an equal `RawSession`; and a legacy stamp maps to `HarnessStamp(harness_id="cct", version=cct_version, sha=cct_sha, instructions_digest=instructions_digest, config_digest=providers_digest, cli_version=cli_version, mixed=mixed)` and back, while a contract stamp whose `harness_id` is not `"cct"` never fills a `cct_*` field.
- FR-8: `agentic_records.testing.assert_source_conforms(source, root)` passes for a conforming synthetic source and raises `AssertionError` naming the violation for a source with no `Capabilities`, an item that is neither `AgentRecord` nor `Run`, a step whose timestamp and `ts_basis` disagree (a timestamp with `order_only`, or a stamped basis with none), a repeated step `seq`, a `tool_result` with no matching `tool_call`, or a record capability `True` that its source declares `False`; and every source that `session_analytics._register.register_all()` registers passes it against a fixture.
- FR-9: `agentic_records/registry.py` provides `register_source`, `register_evaluator`, `register_projector`, `register_sink`, the matching `get_*` and `list_*_ids` functions and `list_sources()`; registering an id twice raises `DuplicateRegistrationError`; `list_sources()` returns for each source its `source_id`, `contract_version` and all twelve `capabilities` values; `session_analytics.registry.register_adapter` registers through it, `scripts/session_analytics/_register.py` still names every built-in, and `session-analytics list` prints the `list_sources()` entries under a `sources` key beside the existing `adapters` and `judges` keys.
- FR-10: A source shipped outside the repository registers through an `agentic_records.sources` entry point (a `*.dist-info` directory with an `entry_points.txt` on `sys.path`, and no edit to `_register.py`): after `register_all()` it appears in `list_sources()` and `list_adapter_ids()`, and `ingest()` stores the `AgentRecord` it yields; an entry point that fails to import is skipped with a logged warning and does not stop the others from registering.
- FR-11: `Capabilities.turn_identity` replaces `SessionAdapter.exposes_turn_identity`: no Python file under `scripts/session_analytics/` outside `tests/` contains `exposes_turn_identity`; every built-in source declares a `Capabilities` with all twelve fields set explicitly; Claude Code declares `turn_identity=True` and Aider and Pi declare `turn_identity=False`; and `threads.lineage_support()` answers `native` only when the source declares `turn_identity=True` and `unsupported` when it declares `False` or `None`.
- FR-12: Lineage detection is gated on `turn_identity` (rule 5, defect 1): `ingest()` calls `threads.detect_for_session` only for a record whose `capabilities.turn_identity` is `True`, and `threads.backfill()` skips sources of a copilot whose source does not declare `True`; `threads.uuids_from_transcript` skips a line that decodes to anything but a JSON object; and ingesting a non-Claude source whose source file contains a line decoding to a JSON string raises nothing and logs no warning or error.

### Steps, tool outcomes and redaction

- FR-13: SA stores every step: the new tables `agent_record` (one row per stored session holding `kind`, `kind_basis`, `driver`, `role`, `agent`, `effort`, `engine`, `status`, `stop_reason`, `run_key`, capabilities, usage, harness, artifacts, lineage and attributes) and `agent_step` (one row per `Step`, including `thought`, `permission`, `lifecycle`, `usage`, `delegation` and `error` steps) are written at ingest; only `prompt`, `human_input`, `message`, `tool_call` and `tool_result` steps become `copilot_turn`, `copilot_tool_call` and `copilot_tool_result` rows, and no other step type appears in an existing API or MCP response or in a turn, tool-call or error count; and `_SCHEMA_VERSION` is 15 with its per-version comment, and a store created before version 15 is refused with the remedy "recreate the store, then run `session-analytics ingest --full`".
- FR-14: A tool result whose outcome was not reported is stored, neither dropped nor invented (defect 2): a `tool_result` step with `is_error=None` produces a `copilot_tool_result` row with `is_error` NULL and `status` `completed`, also when its output is empty; `copilot_session.error_count` and `copilot_error` count only `is_error=True`; and the step's `exit_status`, `ts` and `duration_ms` are stored on its `agent_step` row, an `exit_status` of `0` reading back as `0`.
- FR-15: Redaction happens before the first write and capabilities are recomputed after it (rule 7): `agent_step` text, input, output and string attributes pass through the redaction functions turns, tool inputs and tool results use, so under `code` no canary placed in a code fence, a tool input or a tool output appears in any `agent_step` or `agent_record` column; and the stored `agent_record` capabilities have `tool_input=False` and `tool_output=False` under `code` and `metadata-only`, additionally `prompt=False` and `thinking=False` under `metadata-only`, and the source's values unchanged under `none`.

### Runs, expectations, observations and feedback

- FR-16: Runs, expectations and observations have a home independent of any producer: the new tables `run`, `run_agent`, `run_subject`, `run_expectation` and `observation` store every `Run` a source yields during `ingest()`, idempotently on `(source_id, run_key)`; `relational.runs.load_run()` reads a stored run back equal to the `Run` that was stored; and `relational.runs.add_observation()` records an `Observation` made after the run, such as `change.merged`, on a stored run or on any other `EntityRef` target.
- FR-17: The auto-build verdict is an observation: `api.auto_build.set_verdict` writes `Observation(name="change.verdict", authority=Authority.HUMAN, value=<verdict>)` targeting the run's `EntityRef`, keeping one current verdict per run, `clear_verdict` removes it, the runs list and run detail payloads of the API and of `session-analytics runs` keep their keys and values, and the `auto_build_verdict` table is no longer created.
- FR-18: An auto-build `RecordSource` with `source_id` `auto-build` reads the ledgers under the ledger root into `Run` records — `run_key` `<feature_id>:<attempt_id>`, the ledger's outcome and status verbatim (rule 4), one `Expectation` per frozen requirement with its `statement_sha` as `statement_digest`, one `Observation` with `expectation_id` and `state` per verifier result, and one `AgentSlot` per recorded session; `session-analytics expectations` stores through it into the FR-16 tables; `expectations.list_runs()` returns the same keys and values as at 042aab1 for the same ledgers; and the tables `expectation_run`, `expectation`, `expectation_result` and `expectation_session` are no longer created.
- FR-19: A benchmark `RecordSource` with `source_id` `benchmark` turns each `run-record.json` and its `score.json` into a `Run` whose `outcome` is the score's `result` verbatim, with a `benchmark_task` subject, an `AgentSlot` for the session the record names and one `Observation` per score fact; `session-analytics correlate` stores those runs in the FR-16 tables and still writes `benchmark_result` rows identical to 042aab1's for the same runs root.
- FR-20: Feedback targets any `EntityRef`: `feedback.add_feedback_record(db, feedback)` accepts a `Feedback` whose target type is `run`, `agent_record`, `step`, `artifact`, `subject` or `observation` and applies the existing name, value, source and supersession rules; `feedback.list_feedback_for(db, target)` and `feedback.to_contract(row)` read rows back as `Feedback` records; and the existing session, turn and tool-call feedback functions, API routes and payloads are unchanged.

### Evaluations

- FR-21: Judge output is readable as `Evaluation(kind="judge")`: `judge.evaluations.judge_evaluations(db, session_ref)` returns one `Evaluation` per stored `heuristic_label` row, targeting the turn's `step` `EntityRef`, and one per stored `session_analysis` row, targeting the session's `agent_record` `EntityRef`, carrying `judge_model`, the rubric name or kind and prompt version as `rubric_id`, and `status="failed"` for a row whose parse did not succeed; neither table changes.
- FR-22: `agentic_records.protocols.run_evaluator(evaluator, target, ctx)` enforces rules 2 and 8: when a name in `evaluator.requires` is not a `Capabilities` field whose value on the target `AgentRecord` is `True`, when the target is a `Run` and `requires` is not empty, or when `requires` contains `human_turns` and the target's `driver` is not `Driver.HUMAN`, it returns an `Evaluation` with `status="not_measurable"`, no metrics and the reason in `inputs_seen`, without calling `evaluate`; it never reads `kind`.
- FR-23: Three evaluators ship in `agentic_records.builtin.evaluators`, each declaring `requires`: `headless.trajectory` (requires `tool_input`; metrics `repeated_commands`, `edit_churn` and `failures_observed`, the last measured `lower_bound` when any tool result reports no outcome), `headless.efficiency` (requires `timestamps`; idle waits over the threshold in `builtin/evaluator-defaults.json`, time per step type from stamped steps only, cost per step type per `cost_unit`, and `steps_without_time`), and `run.expectations` (requires nothing; per expectation `not_met` if any of its observations is, else `unknown` if any is `unknown`, else `waived` if any is `waived`, else `met`, and `unevaluated` with none; `rate` is met / (met + not_met), a waived expectation counting in neither, measured `no` when nothing was evaluated).
- FR-24: SA stores and serves evaluations: the new `evaluation` table holds one current `Evaluation` per `(evaluator_id, target)`, and `session-analytics evaluate [--session ID] [--run KEY] [--out FILE]` runs every registered evaluator through `run_evaluator` over the stored records and runs, stores the results and writes them, followed by the FR-21 judge evaluations, as JSON Lines of `to_dict(Evaluation)`.

### Event log

- FR-25: `agentic_records.builtin.projector.DefaultProjector` (`projector_id` `default`) turns every step of every `AgentRecord` and every observation of every `Run` into one `LogEvent` whose objects link its record, its run and the run's subjects; its `activity` comes from `vocab/activities.json` through canonical tool names and is never a raw tool name; a step without a timestamp yields `ts=None` with `ts_basis` `order_only` (rule 3); and `select_process(events, definition)` keeps only events whose `ts_basis` is in `include_ts_basis`, whose activity is in the definition's `activity_set` and which carry an object of `case_object_type`.
- FR-26: `agentic_records.builtin.ocel.Ocel2JsonSink` writes an OCEL 2.0 JSON document with `objectTypes`, `eventTypes`, `objects` and `events`, every event having `id`, `type`, `time`, `attributes` and `relationships`, leaves out each event without a timestamp and returns their count in the `write()` summary; and `session-analytics eventlog --out FILE [--process KEY]` projects the stored records and runs through the default projector into that sink, leaving out sessions of a project now configured `ingest: off`.

### The Kiro source, docs and CI

- FR-27: The `kiro-stream-json` source in `scripts/session_analytics/adapters/kiro_stream_json.py` is derived from the recorded capture: its test fixture is byte-identical to `specs/agentic-records/origin/captures/kiro-cli-3.8.1-stream-json.jsonl`, and loading the fixture yields one `AgentRecord` with `native_id` `sess_20912b52-5abe-4dd2-bfe0-53c17255a87c`, `kind` `Kind.HEADLESS` with `kind_basis` `stream-json output implies --no-interactive (kiro-cli 3.8.1, chat --help)`, `driver` `Driver.UNKNOWN`, `engine` `v3`, `status` `success`, `stop_reason` `end_turn`, six `tool_call` and six `tool_result` steps (`exit_status` 0, 0, 0 and 1 on the four `execute` results; `exit_status` and `is_error` `None` on the read and the write), ten `permission` steps, one `message` step whose text equals `runFinished.finalText`, exactly two stamped steps (basis `observed`), `usage.cost` 0.1641288135986733 with `cost_unit` `credits`, and the capabilities listed under Key Entities; a line that is not a JSON object is skipped and counted, never raised.
- FR-28: Ingesting the Kiro fixture into a temporary SQLite store writes one session with two turns, six `copilot_tool_call` rows and six `copilot_tool_result` rows of which two have `is_error` NULL, an `error_count` of 1, one `agent_step` row per step, no `thread_member` row, and no logged warning.
- FR-29: `scripts/session_analytics/README.md` has a section on the record contract that says an existing store must be recreated and re-ingested with `session-analytics ingest --full` because there is no migration, and documents the `evaluate` and `eventlog` commands; `packages/agentic-records/README.md` states the contract version, the eight rules and the offline install; `CHANGELOG.md` `[Unreleased]` names #583 and the store recreate; `docs/repo-structure.md` lists `packages/agentic-records/`; and `.github/workflows/session-analytics-smoke.yml` triggers on `packages/agentic-records/**` and runs the package's tests under Python 3.11.

## Constraints / What NOT to Build

- No release: no git tag (`agentic-records-v0.1.0` is the owner's to cut),
  no PyPI publish, no harness version bump. Installability is proven
  offline only (FR-1).
- No third-party runtime dependency in `agentic_records`; no test that
  needs `jsonschema`. `requires-python >= 3.11`.
- No Studio (`studio/`) change. Every existing API and MCP response keeps
  its keys; the Studio rule below decides what is shown.
- No migration code and no compatibility shim for an old store (owner
  ruling on #371). The schema goes to 15 once for the whole feature; a
  pre-15 store is refused with the recreate remedy.
- Nothing in the build or its tests reads or writes the owner's live
  stores or anything under the user's home harness directory; tests use
  temporary directories and `sqlite://` or temp-file DSNs. Tests write
  nothing inside the repository.
- No OpenTelemetry or MLflow import or export (issue's Alternatives).
- No harness-specific source or sink of another tool in this repository;
  the entry-point registry is how they register.
- No hard-coded structured data or magic strings: vocabularies,
  thresholds and source defaults are JSON data; a string crossing a
  module boundary is a named constant defined once.
- `Capabilities` has no defaults. A fact a source cannot establish is
  `None` (unknown), never `False`. Credits are never converted.
- No code or config file outside Markdown and tests spells the user's
  harness home directory (`tests/test-shared-structure.sh` home guard).
- `0.x` is unstable: no promise of compatibility beyond what FR-3 states.

## Key Entities

**Records and protocols** — as the origin sections cited in the Summary,
in `agentic_records/model.py` and `agentic_records/protocols.py`.

**Deviations from the origin draft (the only ones):**
1. `LogEvent.ts` is `Optional[str]`: the field keeps its position (third,
   after `activity`) and has no default, so the line is exactly
   `ts: Optional[str]`. `None` only with `ts_basis` `order_only`. Rule 3
   forbids a fabricated timestamp and an order-only step has none. Every
   other annotation in `model.py` is written exactly as the origin writes
   it (the module keeps `from __future__ import annotations`), in the
   origin's field order; FR-3's checker compares annotation text.
2. `model.py` also defines `to_dict()`, `from_dict()`, `ref_of(item)`
   (the `EntityRef` of an `AgentRecord` or `Run`), `step_key(native_id,
   seq)` (`"<native_id>#<seq>"`) and named constants for every closed
   string set the draft writes as `str` (entity types, evaluation kinds
   and statuses, `measurable` values, severities, lineage relations and
   confidences, lifecycles, feedback sources).
3. Added modules (the layout is otherwise the issue's):
   `agentic_records/vocab/__init__.py` (vocabulary loaders),
   `agentic_records/builtin/` (`evaluators.py`, `evaluator-defaults.json`,
   `projector.py`, `ocel.py`), `protocols.run_evaluator()`, and
   `packages/agentic-records/tests/`.

**Capabilities of the built-in sources.** Claude Code `turn_identity=True`;
Aider and Pi `turn_identity=False`; the other fields per plan.md
"Capabilities table". `auto-build` and `benchmark` yield only runs and
declare every field `None`. `kiro-stream-json` (from the capture):
`tool_input`, `tool_output`, `tool_exit_status`, `cost` and `timestamps`
`True`; `human_turns`, `prompt`, `tool_duration`, `thinking`, `tokens`,
`turn_identity` and `delegation` `None`.

**`vocab/activities.json`.** `{"version", "steps", "observations",
"processes"}`. `steps` maps each `StepType` value to an activity name;
`tool_call` and `tool_result` map to an object keyed by canonical tool
name with a `"*"` fallback. `observations` maps an observation name, or a
prefix pattern `"<prefix>.*"`, to an activity, with a `"*"` fallback; the
longest match wins. `processes` maps a process key (`agent`, `run`) to
`{"case_object_type", "activities": [...]}`, every listed activity being
a value of `steps` or `observations`. `ProcessDefinition.activity_set` is
a process key.

**SA store additions** (all in `config_data/ddl/postgres/`, shared by
both dialects): `agent_record`, `agent_step` (FR-13), `run`, `run_agent`,
`run_subject`, `run_expectation`, `observation` (FR-16), `evaluation`
(FR-24), target columns on `feedback` (FR-20), `copilot_tool_result.is_error`
nullable (FR-14). Removed: `auto_build_verdict`, `expectation_run`,
`expectation`, `expectation_result`, `expectation_session`.

**The Studio rule.** `prompt` and `human_input` steps become user turns,
`message` steps assistant turns; a `tool_call` attaches to the current
assistant turn or opens an assistant turn with empty text; a
`tool_result` fills its call's result. `thought`, `delegation`,
`permission`, `usage`, `lifecycle` and `error` steps are stored in
`agent_step` only: not shown, not counted. A result with `is_error=None`
is served as today's schema allows (`has_result: true`, `is_error: null`,
`status: "completed"`).

**Rule implementation in SA.** Rule 1: compat and `to_dict` keep `None`
apart from zero. Rule 2: FR-22. Rule 3: FR-25, FR-26, FR-27. Rule 4:
statuses, outcomes and stop reasons stored as the source wrote them
(FR-18, FR-19, FR-27). Rule 5: FR-11, FR-12. Rule 6: FR-6, FR-25. Rule 7:
FR-15. Rule 8: FR-22; nothing is inferred from `kind`.

**Kiro mapping** (from the capture; details in plan.md D26): `tool_call`
→ `tool_call` step, `tool_name_raw` the ACP `kind`; `tool_call_update`
with status `completed`/`failed` → `tool_result` step (`exit_status` from
`rawOutput.exitCode`, `is_error` = `exit_status != 0` when present, else
`True` for `failed`, else `None`; native status kept in attributes);
`pending_interaction` and `interaction_resolved` → `permission` steps;
consecutive `agent_message_chunk`s sharing a `replayId` → one `message`
step; `runStarted`, `turn_start`, `turn_end`, `turn_completion`,
focus status changes and `runFinished` → `lifecycle` steps (only
`turn_start`/`turn_end` carry a timestamp); `metadata.meteringUsage` → a
`usage` step and the record's `usage`. The record is `kind` `headless`
(stream-json output implies `--no-interactive`, per `kiro-cli chat
--help` in 3.8.1) and `driver` `unknown` (who supplied the prompt is not
in the events). The vocabulary gains `"execute": "bash"`.

## Success Criteria

- Every FR-N verifier in `verification.yaml` exits 0 on the final head.
- The driver's test command passes after every phase, with only the
  host-only `TestParquetRoundTrip` deselected.
- `python3 -m unittest discover -s scripts/session_analytics/tests`
  (with `PYTHONPATH=scripts:packages/agentic-records:.`) and the
  package's own unittest run both pass.
- `bash tests/test-shared-structure.sh`, `bash scripts/check-doc-accuracy.sh`,
  `bash scripts/generate-config-reference.sh --check` and
  `bash scripts/validate-spec.sh --all` pass on the final head.
- No file under the user's home harness directory changes during the run.
