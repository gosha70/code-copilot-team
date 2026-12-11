# Tasks: agentic-records (#583)

<!-- Ten phases, one commit each, driven by scripts/auto-build-loop.sh.
     Each phase section below is complete on its own: a build session sees
     only its own `## US<n>:` section plus spec.md. Every phase leaves the
     whole test command green. Text above the first `## US` heading is not
     shown to any session. -->

## US1: package foundation — records, protocols, vocabularies, schemas (phase 1, FR-1..FR-6)

**Read first:** `specs/agentic-records/plan.md` sections "Phase 1",
D5, D6, D11, D11a, D14, D15, D28 and "Requirement → verifier → phase";
the origin snapshot `specs/agentic-records/origin/2026-12-07-issue-583.md`
sections "Package layout", "Records (`model.py`, draft 0.1)", "Protocols
(`protocols.py`)", "Versioning". The records are normative field for field.

**Rules for this session:** do not run `git commit`, `git push` or change
branches; do not edit anything under `specs/`; write nothing outside this
repository; never read or write the user's home harness directory or any
store in it — tests use `tempfile` directories only and write nothing in
the repository. No third-party import in `agentic_records`. No hard-coded
structured data in code; closed string sets are named constants defined
once. Do not spell the user's home harness path (tilde + `.cct`) in any
non-Markdown, non-test file. Tests are `unittest.TestCase` classes.

| # | Task | File(s) |
|---|------|---------|
| 1 | `pyproject.toml`: setuptools backend (`requires = ["setuptools>=61"]`, `build-backend = "setuptools.build_meta"`); `[project]` `name = "agentic-records"`, `version = "0.1.0"`, `requires-python = ">=3.11"`, `dependencies = []`, `license = {text = "MIT"}`, a one-line `description`; `[tool.setuptools.packages.find] include = ["agentic_records*"]`; `[tool.setuptools.package-data]` so `schemas/*.json` and `vocab/*.json` ship (phase 8 adds `builtin/*.json`); the offline-install test (task 16) proves they are installed | `packages/agentic-records/pyproject.toml` |
| 2 | `model.py`: keep `from __future__ import annotations`; every enum and frozen dataclass of the origin draft, same names, field order, defaults, enum values, and each annotation written with exactly the origin's text (`Optional[str]`, `tuple[Step, ...]`, `Mapping[str, Value]`, ...) — `specs/agentic-records/verify/fr_check.py FR-3` compares annotation text, order and defaults against the origin code block; `CONTRACT_VERSION = "0.1.0"` defined here only; the deviations of spec Key Entities: `LogEvent.ts` keeps its third position with the line `ts: Optional[str]` and no default, `to_dict(record)` (enums → values, tuples → lists, nested dataclasses → dicts, every field present, `None` → null), `from_dict(cls, data)` (rebuilds nested types from the annotations; `ValueError` on a missing required field or unknown enum value; unknown keys ignored), `ref_of(item)` (`EntityRef("agent_record", source_id, native_id)` / `EntityRef("run", source_id, run_key)`), `step_key(native_id, seq)` → `"<native_id>#<seq>"`, and named constants for entity types, evaluation kinds (`facts`, `outcome`, `judge`) and statuses (`completed`, `not_measurable`, `failed`), measurable values (`yes`, `lower_bound`, `no`), severities, lineage relations and confidences, lifecycles (`start`, `complete`, `instant`), feedback sources (`human`, `judge`, `code`) | `packages/agentic-records/agentic_records/model.py` |
| 3 | `protocols.py`: `EvalContext`, `RecordRef`, `Loaded`, runtime-checkable `RecordSource`, `Evaluator`, `Projector`, `Sink`, `Judge` exactly as the origin's Protocols section | `packages/agentic-records/agentic_records/protocols.py` |
| 4 | `__init__.py` re-exports `CONTRACT_VERSION` and the public names of `model` and `protocols` | `packages/agentic-records/agentic_records/__init__.py` |
| 5 | `git mv scripts/session_analytics/config_data/tool-name-map.json packages/agentic-records/agentic_records/vocab/tool-names.json`; keep every `map` entry; the `_comment` may name the new path | both paths |
| 6 | `vocab/__init__.py`: `load_tool_names()` (cached, keys lowercased), `canonical_tool_name(raw)` (unmapped → lowercased raw, empty → `""`), `load_activities()` (cached; validates the structure below; `ValueError` on a bad file); read files with `importlib.resources.files(__package__)` so an installed copy works | `.../agentic_records/vocab/__init__.py` |
| 7 | `vocab/activities.json`: `{"version": "0.1.0", "steps": {...}, "observations": {...}, "processes": {...}}` — `steps` maps every `StepType` value to an activity name, with `tool_call` and `tool_result` mapping to `{canonical tool id: activity, ..., "*": fallback}` covering every canonical id in `tool-names.json`; `observations` maps `change.verdict`, `change.merged`, `check.*`, `verifier.*`, `benchmark.*`, `finding.*` and `*`; `processes` = `{"agent": {"case_object_type": "agent_record", "activities": [...]}, "run": {"case_object_type": "run", "activities": [...]}}`, every listed activity a value of `steps` or `observations`. Activity names are short verb phrases (`Run command`, `Read file`, ...), never a raw tool name | `.../agentic_records/vocab/activities.json` |
| 8 | Seven JSON Schemas (draft 2020-12): `agent_record`, `run`, `observation`, `feedback`, `evaluation`, `log_event`, `process_definition`, each `<name>.v1.json` with `"$schema"`, `"$id"` ending in `<name>.v1.json`, `"x-contract-version": "0.1.0"`, `"type": "object"`, `"additionalProperties": true`, `properties` for every field, `required` = fields without a default, `Optional` fields typed `[<type>, "null"]`, enums listing the enum values, nested records under `$defs` with `$ref`. Generate them however you like but leave only the JSON files in the tree (no generator script) | `.../agentic_records/schemas/*.v1.json` |
| 9 | SA bootstrap (plan D11): in `scripts/session_analytics/__init__.py`, if `importlib.util.find_spec("agentic_records") is None` and `Path(__file__).resolve().parents[2] / "packages" / "agentic-records"` is a directory, append it to `sys.path`; keep the module comment and add one line explaining why | `scripts/session_analytics/__init__.py` |
| 10 | `normalize/tool_names.py` reads through `agentic_records.vocab.canonical_tool_name`; remove `_MAP_FILE` and the local loader; fix the module comment; `config.py` `load_map` docstring stops naming `tool-name-map.json` | `scripts/session_analytics/normalize/tool_names.py`, `scripts/session_analytics/config.py` |
| 11 | CI: in `.github/workflows/session-analytics-smoke.yml` add `packages/agentic-records/**` to `on.pull_request.paths`; change the unittest step's `PYTHONPATH=scripts:.` to `PYTHONPATH=scripts:packages/agentic-records:.`; add a job `agentic-records` (`runs-on: ubuntu-latest`, `timeout-minutes: 5`, checkout, `actions/setup-python@v5` with `python-version: '3.11'`, a step `python -m pip install setuptools wheel` (build tools of the install test, not package dependencies), then `PYTHONPATH=packages/agentic-records python3 -m unittest discover -s packages/agentic-records/tests -v`). README "Tests" block: same new `PYTHONPATH` | `.github/workflows/session-analytics-smoke.yml`, `scripts/session_analytics/README.md` |
| 12 | Package tests (no `__init__.py` in `tests/`): `test_ar_model.py` — `TestModelMatchesOrigin` (a table transcribed from the origin draft: for every class the ordered field names, which have defaults and the default values, and every enum's members/values; compared with `dataclasses.fields` and the enums; also `LogEvent.ts` is the one deviation), `TestSerialization` (round trip of one instance of every dataclass incl. nested; `from_dict` raises `ValueError` for a missing required field and a bad enum value; unknown keys ignored), `TestNoneIsNotZero` (`Usage(tokens_input=0)` vs `None`, `Step(exit_status=0)`, `Step(is_error=False)` vs `None`, `text=""` vs `None` survive the round trip distinct) | `packages/agentic-records/tests/test_ar_model.py` |
| 13 | `test_ar_schemas.py` — `TestContractVersion` (pyproject `version` read with `tomllib` == `CONTRACT_VERSION` == every schema's `x-contract-version`; `CONTRACT_VERSION` assigned only in `model.py`, by `ast` scan of the package), `TestSchemaParity` (for each schema and each `$defs` entry: `properties` keys == dataclass field names, `required` == fields without default, enum lists == enum values; the set of top-level files is exactly the seven). `TestSchemaSamples` arrives in phase 2 — do not add it now | `packages/agentic-records/tests/test_ar_schemas.py` |
| 14 | `test_ar_vocab.py` — `TestToolNames` (the map equals the 042aab1 entries: embed that expected dict in the test from the moved file's content; case-insensitive lookup; unmapped → lowercased), `TestActivitiesData` (version == `CONTRACT_VERSION`; every `StepType` value has an entry; every process activity is a value of `steps`/`observations`; no activity string equals a key of `tool-names.json`) | `packages/agentic-records/tests/test_ar_vocab.py` |
| 15 | `test_ar_protocols.py` — `TestProtocols` (`RecordRef` frozen with the origin fields; a minimal conforming class of each protocol passes `isinstance`, a class missing a member fails) | `packages/agentic-records/tests/test_ar_protocols.py` |
| 16 | `test_ar_install.py` — `TestPyproject` (name, `requires-python`, empty `dependencies`), `TestStdlibOnly` (every `agentic_records/**/*.py` import resolves to `sys.stdlib_module_names` or `agentic_records`), `TestOfflineInstall` per plan D11a: first assert `setuptools` and `wheel` are importable in the running interpreter (if not, FAIL with a message naming the missing module — never skip); copy the package to a temp dir; build a wheel with the running interpreter: `sys.executable -m pip wheel --no-index --no-deps --no-build-isolation -w <tmp>/wheels <copy>` (the copy gets `build/` and `*.egg-info`, the repository stays clean); `sys.executable -m venv <tmp>/venv`; `<venv>/bin/python -m pip install --no-index --no-deps <tmp>/wheels/*.whl`; then from cwd `<tmp>` with `PYTHONPATH` removed run `<venv>/bin/python -I -c` importing `agentic_records`, printing `CONTRACT_VERSION`, loading every `vocab/*.json` and listing `schemas/*.v1.json` through `importlib.resources`; assert the output. No skip on any Python version | `packages/agentic-records/tests/test_ar_install.py` |
| 17 | SA tests: `test_contract_vocab.py::TestNormalizeReadsVocab` (`normalize()` equals `canonical_tool_name()` for every map key and for an unmapped name; `scripts/session_analytics/config_data/tool-name-map.json` does not exist); `test_contract_protocols.py::TestJudgesSatisfyContract` (after `register_all()`, an instance from every judge factory in `session_analytics.judge.registry` is an instance of `agentic_records.protocols.Judge`; construct without network) | `scripts/session_analytics/tests/test_contract_vocab.py`, `scripts/session_analytics/tests/test_contract_protocols.py` |

**Checkpoint US1 (done when):**
- [ ] `python3.11 specs/agentic-records/verify/fr_check.py FR-1 FR-2 FR-3 FR-5 FR-6` exits 0 (FR-4 completes in phase 2). The checker and its map are the orchestrator's: never edit anything under `specs/`, including `specs/agentic-records/verify/`. Every test class plan.md's "Requirement → verifier → phase" table names is written under exactly that file path and class name
- [ ] `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q packages/agentic-records/tests scripts/session_analytics/tests/test_contract_vocab.py scripts/session_analytics/tests/test_contract_protocols.py` passes, with `TestOfflineInstall` run (not skipped) under python3.11
- [ ] `PYTHONPATH=packages/agentic-records python3.11 -m unittest discover -s packages/agentic-records/tests` passes
- [ ] the full command passes: `env PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests packages/agentic-records/tests --deselect scripts/session_analytics/tests/test_export.py::TestParquetRoundTrip`
- [ ] `git status` shows no `*.egg-info`, `build/` or other stray file

## US2: the transition layer and the conformance kit (phase 2, FR-7, FR-8; FR-4 samples)

**Read first:** `specs/agentic-records/plan.md` sections "Phase 2", D12,
D21 (for later), D28; the origin snapshot sections "Records", "Transition
inside Session Analytics" and "Rules the contract states"; the current
`scripts/session_analytics/contracts.py` and the three adapters in
`scripts/session_analytics/adapters/`.

**Rules for this session:** do not run `git commit`, `git push` or change
branches; do not edit anything under `specs/`; write nothing outside this
repository; never touch the user's home harness directory or its stores —
tests use `tempfile` only and write nothing in the repository. No
third-party import in `agentic_records`. Named constants for every key
string that crosses a module boundary. Do not spell the user's home
harness path in non-Markdown, non-test files. `unittest.TestCase` tests.
This phase changes no behaviour of Session Analytics.

| # | Task | File(s) |
|---|------|---------|
| 1 | Move `SessionRef`, `RawToolCall`, `RawTurn`, `HarnessStamp` (renamed `RawHarnessStamp`) and `RawSession` from `session_analytics/contracts.py` into `compat.py`, field for field, docstrings kept. `contracts.py` imports them from `agentic_records.compat` and re-exports `SessionRef`, `RawToolCall`, `RawTurn`, `RawSession` and `RawHarnessStamp as HarnessStamp`; `SessionAdapter` stays in `contracts.py` unchanged | `packages/agentic-records/agentic_records/compat.py`, `scripts/session_analytics/contracts.py` |
| 2 | `compat.py`: `CCT_HARNESS_ID = "cct"`; `compat.`-prefixed attribute key constants; `from_raw_session(raw, *, capabilities, kind=Kind.UNKNOWN, driver=Driver.UNKNOWN, kind_basis=<constant>)` and `to_raw_session(record)` per plan D12 (lossless for adapter output; `RawSession.metadata` whole in `attributes["compat.metadata_json"]`); harness mapping per FR-7 (a contract stamp with `harness_id` other than `"cct"` leaves every `cct_*` field `None` but keeps `cli_version`, `instructions_digest`, `mixed`); `group_turns(record)` (the spec's Studio rule; returns, per turn, the turn step's seq or `None` for an opened-empty assistant turn, its role, and its tool steps) used by `to_raw_session` for records without `compat.` attributes; `to_record_ref(SessionRef)` / `to_session_ref(RecordRef)` (non-scalar metadata → `ValueError`) | `.../agentic_records/compat.py` |
| 3 | `compat.LegacyAdapterSource(adapter)`: `source_id = adapter.copilot_id`, `contract_version = CONTRACT_VERSION`, `capabilities` read from `adapter.capabilities` (until phase 3 adds it, accept an explicit `capabilities=` argument), `discover(root, *, since=None)` → `to_record_ref` of `adapter.discover(root)` (with `since` an ISO-8601 string, keep refs whose `latest_mtime` is at or after it), `load(ref)` → `[from_raw_session(adapter.load(to_session_ref(ref)), capabilities=self.capabilities)]`, `.adapter` exposes the wrapped object. `compat.SourceSessionAdapter(source)`: `copilot_id`, `capabilities`, `discover(root)` → `SessionRef`s, `load(ref)` → `to_raw_session` of the loaded `AgentRecord` whose `native_id` equals `ref.native_session_id` (`LookupError` when none) | `.../agentic_records/compat.py` |
| 4 | `testing.py`: `assert_source_conforms(source, root) -> dict` checking every condition of FR-8 plus: `isinstance(source, RecordSource)`; `source_id` non-empty; `contract_version` same major and (for `0.x`) same minor as `CONTRACT_VERSION`; every capability in `(True, False, None)`; refs carry the source's id and existing files; records carry the source's id; step `seq` strictly increasing; `parent_seq` names an earlier step; every attribute value a `Value` scalar; every observation's `expectation_id` (when set) names one of the run's expectations; `from_dict(type(x), to_dict(x)) == x` for each item. Each failure is an `AssertionError` whose message names the rule. Also `sample_agent_record()`, `sample_run()`, `sample_records()` (one instance of every top-level record type, using every `StepType`) | `.../agentic_records/testing.py` |
| 5 | Package tests: `test_ar_compat.py` — `TestLegacyTypes` (field names and defaults equal the 042aab1 definitions; `session_analytics`-free import), `TestHarnessMapping` (both directions; non-`cct` stamp), `TestRoundTripSynthetic` (a hand-built `RawSession` with user/assistant turns, tool calls with and without results, `0` tokens, `is_sidechain`, metadata with a list and a dict, a harness stamp → `to_raw_session(from_raw_session(raw)) == raw`; a native record with tool calls before any message groups into the turns the Studio rule says) ; `test_ar_testing.py` — `TestConformanceKit` (a good synthetic source passes; one bad source per FR-8 violation each raises `AssertionError` mentioning the rule); `test_ar_schemas.py` gains `TestSchemaSamples` (a stdlib checker in the test file — types incl. `[t, "null"]`, `required`, `enum`, `$ref` to `$defs`, arrays — validates `to_dict` of every `testing.sample_records()` item against its schema) | `packages/agentic-records/tests/test_ar_compat.py`, `test_ar_testing.py`, `test_ar_schemas.py` |
| 6 | SA test `test_contract_compat.py::TestAdapterRoundTrip`: load the Claude Code fixture (`tests/fixtures/claude_code`), the Aider fixture (`tests/fixtures/aider`) and a temp Pi project built the way `tests/test_adapter_pi.py` builds one; for each `RawSession` assert `to_raw_session(from_raw_session(raw, capabilities=<any Capabilities>)) == raw` | `scripts/session_analytics/tests/test_contract_compat.py` |

**Checkpoint US2 (done when):**
- [ ] `python3.11 specs/agentic-records/verify/fr_check.py FR-4 FR-7` exits 0 (FR-8 completes in phase 3; `TestConformanceKit` passes now). Never edit anything under `specs/`, including the checker; test classes go under exactly the paths and names plan.md's verifier table gives
- [ ] `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q packages/agentic-records/tests/test_ar_compat.py packages/agentic-records/tests/test_ar_testing.py packages/agentic-records/tests/test_ar_schemas.py scripts/session_analytics/tests/test_contract_compat.py` passes
- [ ] `grep -n "class RawSession\|class RawTurn\|class RawToolCall\|class SessionRef" scripts/session_analytics/contracts.py` prints nothing
- [ ] the full command passes: `env PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests packages/agentic-records/tests --deselect scripts/session_analytics/tests/test_export.py::TestParquetRoundTrip`

## US3: registry with entry points, Capabilities, lineage gate — defect 1 (phase 3, FR-8 builtins, FR-9..FR-12)

**Read first:** `specs/agentic-records/plan.md` sections "Phase 3",
"Capabilities table", D11, D13, D22, D23, "Callers to trace" (registry
users, `exposes_turn_identity`); the origin snapshot sections
"Registration (`registry.py`)", "Rules" (rule 5), "Found while
prototyping" (defect 1); `scripts/session_analytics/threads.py` around
`uuids_from_transcript` (~l.191), `detect_for_session` (~l.1272),
`backfill` (~l.1377), `lineage_support` (~l.1576);
`scripts/session_analytics/ingest/pipeline.py` (the `detect_for_session`
call ~l.248).

**Rules for this session:** do not run `git commit`, `git push` or change
branches; do not edit anything under `specs/`; write nothing outside this
repository; never touch the user's home harness directory or its stores —
tests use `tempfile` only and write nothing in the repository. No
third-party import in `agentic_records`. Named constants. Do not spell the
user's home harness path in non-Markdown, non-test files.
`unittest.TestCase` tests.

| # | Task | File(s) |
|---|------|---------|
| 1 | `registry.py`: four registries (sources, evaluators, projectors, sinks) of zero-argument factories; `register_source/evaluator/projector/sink(id, factory)`, `get_*(id)` (instantiates; `get_source` raises `ValueError` if the instance's `source_id` differs from the id), `list_source_ids()` etc. (sorted), `list_sources()` → `[{"source_id", "contract_version", "capabilities": {field: value, ...12}}]`, `DuplicateRegistrationError(RuntimeError)`, `UnknownSourceError(LookupError)` (and siblings or one `UnknownComponentError`), `load_entry_points()` over groups `agentic_records.sources`, `.evaluators`, `.projectors`, `.sinks` via `importlib.metadata.entry_points(group=...)` — entry point name = id, loaded object = factory; an import/load error is logged at warning and kept in `entry_point_errors()`; a duplicate id raises; `_reset_for_tests()` | `packages/agentic-records/agentic_records/registry.py` |
| 2 | `SessionAdapter.capabilities: Capabilities` replaces `exposes_turn_identity` in `contracts.py` (carry the reason: no default may answer for a source). Each adapter class sets `capabilities = Capabilities(...)` with all twelve fields per plan "Capabilities table" (Claude Code `turn_identity=True`, Aider and Pi `False`; derive the rest from the adapter code, unknown → `None`), and drops `exposes_turn_identity` | `scripts/session_analytics/contracts.py`, `adapters/claude_code.py`, `adapters/aider.py`, `adapters/pi.py` |
| 3 | `session_analytics/registry.py` delegates to `agentic_records.registry`: `register_adapter(id, factory)` → `register_source(id, lambda: LegacyAdapterSource(factory()))`; re-export `register_source`; `get_source(id)`; `get_adapter(id)` → the wrapped legacy adapter for a `LegacyAdapterSource`, else `SourceSessionAdapter(source)`; `list_adapter_ids()` = registered source ids minus `C.DEDICATED_RUN_SOURCES` (add the constant now as an empty tuple; phase 5 fills it); `UnknownAdapterError` still raised for an unknown id; `_reset_for_tests()` also calls `agentic_records.registry._reset_for_tests()` | `scripts/session_analytics/registry.py`, `scripts/session_analytics/constants.py` |
| 4 | `_register.py`: after adapters, judges and embeddings, call `agentic_records.registry.load_entry_points()`; update the module comment (built-ins are explicit here; out-of-tree sources register through entry points); `unregister_all_for_tests` resets both registries | `scripts/session_analytics/_register.py` |
| 5 | `ingest/pipeline.py`: drive sources per plan "Phase 3": `discover` → `to_session_ref` for selection/incremental/describe; `load(to_record_ref(ref))`; for each `AgentRecord` → `compat.to_raw_session` → today's path; `threads.detect_for_session` only when `record.capabilities.turn_identity is True`; `record_ingested` once per ref; any other item type → `IngestStats.records_skipped += 1` (add it to `as_dict`) and one warning. `discover_sessions` the same way. Stats (`turns`, `tool_calls`, `errors`) computed from the `RawSession` as today | `scripts/session_analytics/ingest/pipeline.py` |
| 6 | `threads.py`: `uuids_from_transcript` skips a decoded value that is not a `dict`; `lineage_support` reads the source's `capabilities.turn_identity` (`True` → `C.LINEAGE_SUPPORT_NATIVE`, else unsupported; unknown id → unsupported as today; keep calling `register_all()` first); `backfill` skips `known_sources` rows whose copilot's source does not declare `True` | `scripts/session_analytics/threads.py` |
| 7 | `cli.py` `_cmd_list`: add `"sources": list_sources()` beside `"adapters"` and `"judges"` | `scripts/session_analytics/cli.py` |
| 8 | Update existing tests that use `exposes_turn_identity` (`tests/test_threads.py` ~l.2330-2395) into capability tests with the same intent; give any test-registered custom adapter a `capabilities` | `scripts/session_analytics/tests/test_threads.py` and any other hit of `grep -rn exposes_turn_identity scripts/` |
| 9 | Package test `test_ar_registry.py`: `TestRegistry` (register/get/list for all four kinds; duplicate → `DuplicateRegistrationError`; unknown → lookup error; id/source_id mismatch → `ValueError`), `TestListSources` (shape: id, version, all twelve capability keys, `None` preserved), `TestEntryPoints` (write `<tmp>/fake_ar_plugin-0.1.dist-info/{METADATA,entry_points.txt}` declaring `[agentic_records.sources] fake-src = fake_ar_plugin:FakeSource` plus `fake_ar_plugin.py`, and a second entry point pointing at a missing module; put `<tmp>` on `sys.path`, `importlib.invalidate_caches()`, `load_entry_points()`; assert `fake-src` registered, the broken one in `entry_point_errors()`, a warning logged; clean `sys.path` and the registry after) | `packages/agentic-records/tests/test_ar_registry.py` |
| 10 | SA `test_contract_sources.py`: `TestRegistryDelegation` (after `register_all()`, `list_source_ids()` ⊇ `claude-code`, `aider`, `pi`; `get_adapter` returns the legacy classes; `list_adapter_ids()` equals the ingestible ids), `TestListCommand` (`session-analytics list` JSON via `cli.main([...])` or the module entry captures stdout: has `adapters`, `judges`, `sources`, each source with 12 capabilities), `TestCapabilitiesDeclared` (every built-in source's `capabilities` is a `Capabilities`; claude `turn_identity is True`, aider/pi `is False`), `TestNoExposesTurnIdentity` (no `.py` under `scripts/session_analytics/` outside `tests/` contains the string), `TestBuiltinSourcesConform` (a dict source id → fixture root built in `setUp` — claude fixture dir, aider fixture dir, a temp Pi project; assert its keys equal the set of built-in source ids from `register_all()` minus entry-point ones, then `assert_source_conforms` for each), `TestOutOfTreeSource` (the dist-info technique of task 9 with a native source yielding one `AgentRecord` from a temp file; after `unregister_all_for_tests()` + `register_all()` it is in `list_sources()` and `list_adapter_ids()`; `ingest(dsn=<temp sqlite>, copilots=[id], root=<tmp>)` stores one `copilot_session` row with `copilot` = its id; `_register.py` is not modified) | `scripts/session_analytics/tests/test_contract_sources.py` |
| 11 | SA `test_lineage_gate.py`: `TestLineageSupport` (claude → native; aider, pi → unsupported; a registered source with `turn_identity=None` → unsupported; unknown id → unsupported), `TestLineageGate` (patch `threads.detect_for_session` with a spy: ingesting the Claude fixture calls it; ingesting a native test source with `turn_identity` `None` and one with `False` never calls it), `TestNonObjectLines` (`uuids_from_transcript` on a file with lines `"a string"`, `[1,2]`, `42` and one valid turn returns that turn's uuid; ingesting a native non-Claude test source whose source file has the line `"just a string"` raises nothing and `assertNoLogs("session_analytics", level="WARNING")` holds) | `scripts/session_analytics/tests/test_lineage_gate.py` |

**Checkpoint US3 (done when):**
- [ ] `python3.11 specs/agentic-records/verify/fr_check.py FR-8 FR-9 FR-10 FR-11 FR-12` exits 0. Never edit anything under `specs/`, including the checker; test classes go under exactly the paths and names plan.md's verifier table gives
- [ ] `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q packages/agentic-records/tests/test_ar_registry.py scripts/session_analytics/tests/test_contract_sources.py scripts/session_analytics/tests/test_lineage_gate.py scripts/session_analytics/tests/test_threads.py` passes
- [ ] `grep -rn exposes_turn_identity scripts/session_analytics --include=*.py | grep -v /tests/` prints nothing
- [ ] the full command passes: `env PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests packages/agentic-records/tests --deselect scripts/session_analytics/tests/test_export.py::TestParquetRoundTrip`

## US4: step-based store tables, unreported tool outcomes — defect 2, redaction (phase 4, FR-13..FR-15)

**Read first:** `specs/agentic-records/plan.md` sections "Phase 4", D16,
D18, D20, D21, D24, "Callers to trace" (`copilot_tool_result.is_error`,
DDL list); the spec's "The Studio rule"; the origin snapshot sections
"Found while prototyping" (defect 2) and rule 7;
`scripts/session_analytics/relational/db.py` (DDL list, per-version
comments, `_REQUIRED_COLUMNS`, `check_schema`),
`relational/store.py` (`upsert_session`, `_delete_children`,
`_insert_turn_tree`), `ingest/redaction.py`.

**Rules for this session:** do not run `git commit`, `git push` or change
branches; do not edit anything under `specs/`; write nothing outside this
repository; never touch the user's home harness directory or its stores —
tests use temp SQLite stores only and write nothing in the repository.
Session Analytics is unreleased: no migration code, no shim for an old
store. Named constants; DDL lives in `config_data/ddl/postgres/` and must
work on both SQLite and Postgres (`{PK}` placeholder, plain types). Do not
spell the user's home harness path in non-Markdown, non-test files.
Existing API and MCP response shapes do not change. `unittest.TestCase`.

| # | Task | File(s) |
|---|------|---------|
| 1 | `015_agent_record.sql`: `agent_record` and `agent_step` exactly as plan "Phase 4" lists (`agent_record.session_ref` UNIQUE FK to `copilot_session(id)`; `agent_step` `UNIQUE (session_ref, seq)` and an index on `session_ref`) | `scripts/session_analytics/config_data/ddl/postgres/015_agent_record.sql` |
| 2 | `001_core.sql`: `copilot_tool_result.is_error BOOLEAN` (drop `NOT NULL DEFAULT FALSE`) with a comment naming schema 15 and the unreported-outcome rule | `.../ddl/postgres/001_core.sql` |
| 3 | `db.py`: add 015 to `_DDL_FILES`; `_SCHEMA_VERSION = 15` with a `# 15:` comment block (adds `agent_record`, `agent_step`; makes `copilot_tool_result.is_error` nullable; a pre-15 store is refused and must be recreated, then `ingest --full`; later phases of #583 extend this block); `_NULLABLE_COLUMNS = (("copilot_tool_result", "is_error"),)` checked in `check_schema` (SQLite `PRAGMA table_info` notnull; Postgres `information_schema.columns.is_nullable`), raising `SchemaMismatch` with the existing remedy wording | `scripts/session_analytics/relational/db.py` |
| 4 | `redaction.capabilities_after(capabilities, mode)` per plan D24 (unknown mode → as `metadata-only`) | `scripts/session_analytics/ingest/redaction.py` |
| 5 | `store.upsert_agent_record(db, session_pk, record, redaction_mode)`: upsert the `agent_record` row (capabilities = `capabilities_after(record.capabilities, mode)`; JSON columns via `agentic_records.model.to_dict` of the nested values; `compat.` attributes not stored), delete and re-insert `agent_step` rows with plan D24 redaction, canonical `tool_name` via `agentic_records.vocab.canonical_tool_name`, `turn_seq` from `compat.group_turns` (or the `compat.sequence_num` attribute for legacy records); `_delete_children` deletes `agent_step` rows for the session first | `scripts/session_analytics/relational/store.py` |
| 6 | `_insert_turn_tree`: result row when `result_is_error is not None or result_text is not None` (unchanged), `is_error = tc.result_is_error` (None → NULL), `status` = `C.STATUS_ERROR` / `C.STATUS_SUCCESS` / `C.STATUS_COMPLETED` for True / False / None, `error_message` and `copilot_error` only for True; add `STATUS_COMPLETED = "completed"`, `TBL_AGENT_RECORD`, `TBL_AGENT_STEP` to `constants.py` | `relational/store.py`, `constants.py` |
| 7 | `compat.to_raw_session`: a `tool_result` step with `output=None` yields `result_text=""` (plan D21); legacy round trips stay equal (a legacy result always has text or a bool) | `packages/agentic-records/agentic_records/compat.py` |
| 8 | `pipeline.py`: after `upsert_session` and metadata, `store.upsert_agent_record(db, session_pk, record, session_redaction)` in the same transaction | `scripts/session_analytics/ingest/pipeline.py` |
| 9 | `relational/records.py`: `load_agent_record(db, session_ref) -> AgentRecord` and `iter_session_refs(db)`; `Step.input` parsed from JSON only for rows stored under `none` (the session's `redaction_mode`), else `None` | `scripts/session_analytics/relational/records.py` |
| 10 | Confirm `mcp/tools.py` (~l.1200-1235) serves a NULL `is_error` as `null` with `has_result: true` and `status: "completed"`; do not change the payload keys | `scripts/session_analytics/mcp/tools.py` (read; change only if it coerces NULL to False) |
| 11 | `test_agent_steps.py` (use a native test source registered for the test, temp SQLite via `ingest()`): `TestStepStore` (a record with one step of every `StepType` → one `agent_step` row each with type, actor, ts, basis, seq, parent_seq; one `agent_record` row with kind, driver, status verbatim; re-ingest is idempotent), `TestStudioRule` (only prompt/human_input/message become turns and tool_call/tool_result tool rows; `turn_count`, `tool_call_count`, `error_count` ignore other types; the session detail payload from `mcp/tools.py` or the API contains no thought/permission/lifecycle/usage text), `TestSchemaVersion15` (`_SCHEMA_VERSION == 15`; a temp store whose `copilot_tool_result.is_error` is `NOT NULL` → `apply_ddl` raises `SchemaMismatch` naming `ingest --full`), `TestUnreportedOutcome` (a completed read with output and no exit status, and a completed write with no output → two result rows, `is_error IS NULL`, `status = 'completed'`, `output_length` 0 for the write; a failed call → `is_error` 1; `error_count` 1), `TestToolResultFields` (`exit_status` 0 stored as 0, 1 as 1, `None` as NULL; `duration_ms` and `ts` stored), `TestRedactedSteps` (under `code`, canaries placed in a fenced code block of a message, in a tool input, in a tool output and in a permission step's text appear in no column of `agent_step` or `agent_record`), `TestCapabilitiesAfterRedaction` (stored capabilities under `none`, `code`, `metadata-only` per plan D24; unit test of `capabilities_after`) | `scripts/session_analytics/tests/test_agent_steps.py` |
| 12 | Fix any existing test that asserted `is_error` is never NULL or counted DDL files/tables (grep `is_error`, `_SCHEMA_VERSION`, `schema_version` in `tests/`) | `scripts/session_analytics/tests/*` |

**Checkpoint US4 (done when):**
- [ ] `python3.11 specs/agentic-records/verify/fr_check.py FR-13 FR-14 FR-15` exits 0. Never edit anything under `specs/`, including the checker; test classes go under exactly the paths and names plan.md's verifier table gives
- [ ] `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests/test_agent_steps.py packages/agentic-records/tests/test_ar_compat.py` passes
- [ ] the full command passes: `env PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests packages/agentic-records/tests --deselect scripts/session_analytics/tests/test_export.py::TestParquetRoundTrip`

## US5: Run, Expectation and Observation tables; the verdict as an observation (phase 5, FR-16, FR-17)

**Read first:** `specs/agentic-records/plan.md` sections "Phase 5", D17,
D18, D19 (run key), D22, "Callers to trace" (`auto_build_verdict`); the
origin snapshot sections "Records" (`Run`, `AgentSlot`, `Subject`,
`Expectation`, `Observation`) and "Transition inside Session Analytics";
`scripts/session_analytics/api/auto_build.py` (~l.496-660),
`config_data/ddl/postgres/009_auto_build_verdict.sql`.

**Rules for this session:** do not run `git commit`, `git push` or change
branches; do not edit anything under `specs/`; write nothing outside this
repository; never touch the user's home harness directory or its stores —
temp SQLite only, nothing written in the repository. No migration code.
DDL works on SQLite and Postgres. Named constants for every observation
name, source id and table name. Do not spell the user's home harness path
in non-Markdown, non-test files. The runs list/detail payloads and the
`session-analytics runs` output keep their keys and values.
`unittest.TestCase`.

| # | Task | File(s) |
|---|------|---------|
| 1 | `016_run.sql`: `run`, `run_agent`, `run_subject`, `run_expectation`, `observation` exactly as plan "Phase 5" lists, with indexes on `run_agent(run_ref)`, `run_subject(run_ref)`, `run_expectation(run_ref)`, `observation(target_type, target_source_id, target_key)` and `observation(run_ref)`. Observation values: a `value_type VARCHAR(10)` column (`bool`, `int`, `float`, `str`, `null`) and exactly one of `value_bool`/`value_num`/`value_text` set, or none for `null`, so a value reads back with its Python type | `scripts/session_analytics/config_data/ddl/postgres/016_run.sql` |
| 2 | `db.py`: `_DDL_FILES` += 016, − `009_auto_build_verdict.sql`; extend the `# 15:` comment (adds the run tables; removes `auto_build_verdict`, whose rows become `change.verdict` observations). Delete `009_auto_build_verdict.sql` | `relational/db.py`, `config_data/ddl/postgres/009_auto_build_verdict.sql` |
| 3 | `relational/runs.py`: `upsert_run(db, run) -> int` (insert or update the `run` row on `(source_id, run_key)`, replace its agents, subjects, expectations and the observations it owns), `load_run(db, ref_or_key) -> Run` (equal to what was stored; `Observation.value` rebuilt from `value_type`), `add_observation(db, observation) -> int` (any `EntityRef` target; `run_ref` set when the target is a stored run), `observations_for(db, target, name=None)`, `delete_observations(db, target, name)` | `scripts/session_analytics/relational/runs.py` |
| 4 | `constants.py`: remove `TBL_AUTO_BUILD_VERDICT`; add `TBL_RUN`, `TBL_RUN_AGENT`, `TBL_RUN_SUBJECT`, `TBL_RUN_EXPECTATION`, `TBL_OBSERVATION`, `OBS_CHANGE_VERDICT = "change.verdict"`, `OBS_CHANGE_MERGED = "change.merged"`, `SOURCE_AUTO_BUILD = "auto-build"`, `SOURCE_BENCHMARK = "benchmark"`, `DEDICATED_RUN_SOURCES = (SOURCE_AUTO_BUILD, SOURCE_BENCHMARK)` | `scripts/session_analytics/constants.py` |
| 5 | `sources/__init__.py` (empty docstring module) and `sources/auto_build.py` with `auto_build_run_key(feature_id, attempt_id) -> str` (`"<feature_id>:<attempt_id>"`, the only place the key is built) | `scripts/session_analytics/sources/__init__.py`, `sources/auto_build.py` |
| 6 | `pipeline.py`: `Run` items → `runs.upsert_run(db, item)` (committed with the ref); count them in `IngestStats.runs_ingested` (add to `as_dict`); `records_skipped` now counts only unknown item types | `scripts/session_analytics/ingest/pipeline.py` |
| 7 | `api/auto_build.py`: `_verdict_rows` reads the current `change.verdict` observations of `auto-build` runs (target key → `attempt_id` from attributes) and returns the same dict; `set_verdict` deletes the run's previous `change.verdict` observation and adds `Observation(target=EntityRef("run", SOURCE_AUTO_BUILD, auto_build_run_key(run["feature_id"], key)), name=OBS_CHANGE_VERDICT, value=verdict, authority=Authority.HUMAN, observed_at=stamp, attributes={"note": note or absent, "attempt_id": key, "feature_id": ...})`; `clear_verdict` deletes it; returned dicts unchanged | `scripts/session_analytics/api/auto_build.py` |
| 8 | Update `tests/test_auto_build_runs.py` (its 3 table references) to read observations; keep every payload assertion | `scripts/session_analytics/tests/test_auto_build_runs.py` |
| 9 | `test_record_runs.py`: `TestRunStore` (store `testing.sample_run()` and a run with two agents, two subjects, expectations and observations of bool, int, float, str and `None` values → `load_run` equals it; upsert twice → one row each), `TestObservationAfterRun` (`add_observation` of `change.merged` on a stored run and of `finding.accepted` on an `EntityRef("artifact", ...)` with no run row → both stored and returned by `observations_for`), `TestPipelineStoresRuns` (a native test source yielding a `Run` and its `AgentRecord`s from one ref → `ingest()` stores the session rows and the run, `runs_ingested` 1), `TestVerdictObservation` (with a temp ledger root as `test_auto_build_runs.py` builds one: `set_verdict` → one `change.verdict` observation with authority `human`; a second `set_verdict` replaces it; `clear_verdict` removes it; `list_runs` payload unchanged; the `auto_build_verdict` table does not exist after `apply_ddl`) | `scripts/session_analytics/tests/test_record_runs.py` |

**Checkpoint US5 (done when):**
- [ ] `python3.11 specs/agentic-records/verify/fr_check.py FR-16 FR-17` exits 0. Never edit anything under `specs/`, including the checker; test classes go under exactly the paths and names plan.md's verifier table gives
- [ ] `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests/test_record_runs.py scripts/session_analytics/tests/test_auto_build_runs.py` passes
- [ ] `grep -rn "TBL_AUTO_BUILD_VERDICT\|auto_build_verdict" scripts/session_analytics --include=*.py --include=*.sql` prints only comments or test assertions of absence
- [ ] the full command passes: `env PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests packages/agentic-records/tests --deselect scripts/session_analytics/tests/test_export.py::TestParquetRoundTrip`

## US6: the auto-build ledger RecordSource; expectations moved onto runs (phase 6, FR-18)

**Read first:** `specs/agentic-records/plan.md` sections "Phase 6", D17,
D19, D22, "Callers to trace" (`expectation_*`); the origin snapshot's
"Transition inside Session Analytics" row for `expectation_run`…;
`scripts/session_analytics/expectations.py` in full (the four
load-bearing rules in its header comment must survive), its tests
`scripts/session_analytics/tests/test_expectations.py`,
`config_data/ddl/postgres/011_expectation.sql` (the comments explain the
rules), `relational/runs.py` from phase 5.

**Rules for this session:** do not run `git commit`, `git push` or change
branches; do not edit anything under `specs/`; write nothing outside this
repository; never touch the user's home harness directory or its stores —
temp SQLite and temp ledgers only, nothing written in the repository. No
migration code. Named constants. Do not spell the user's home harness
path in non-Markdown, non-test files. `expectations.list_runs()` output
keys and values must not change. `unittest.TestCase`.

| # | Task | File(s) |
|---|------|---------|
| 1 | `AutoBuildLedgerSource` in `sources/auto_build.py`: `source_id = C.SOURCE_AUTO_BUILD`, `contract_version = CONTRACT_VERSION`, `capabilities` all twelve `None`; `discover(root, *, since=None)` → one `RecordRef` per ledger dir under `root/<sub>` for `sub in C.AUTO_BUILD_SUBDIRS` (`root=None` → configured `auto_build.ledger_root`; missing root → `[]`), `metadata={"ledger_root": sub}`, `source_files` = the ledger's state/events/contract files that exist, `latest_mtime` their max; `load(ref)` → `[run]` mapped exactly per plan D19 using `expectations.read_ledger`, `results_for`, `run_fingerprint`, `contract_fingerprint`, `normalize_state` (a result the ledger marks waived is carried as `state=ExpectationState.WAIVED`, plan D19 and D37; every other result as `ExpectationState(normalize_state(...))`); a ledger that cannot be read raises `LedgerSkipped(path, reason)` (a `ValueError` subclass) carrying today's skip reason | `scripts/session_analytics/sources/auto_build.py` |
| 2 | `expectations.ingest_runs(db, ledger_root, *, project_dir=None)` iterates the source; on `LedgerSkipped` records today's `SkipReason`; refuses an existing `run` with the same key and a different `run_fingerprint` attribute (report + skip, message unchanged in substance); keeps the "all statements recovered → no recovery" shortcut and the never-demote rule by reading `run_expectation`; fills `Expectation.statement` (via `dataclasses.replace`) only when `accept_statement` verifies the hash; stores with `runs.upsert_run`; keeps every `IngestStats` counter with today's meaning (`sessions_resolved`/`unresolved` count slots whose session is / is not in `copilot_session`) | `scripts/session_analytics/expectations.py` |
| 3 | `list_runs`, `_expectations_for_run`, `_sessions_for_run` read `run` (source `auto-build`), `run_subject`, `run_expectation`, `observation`, `run_agent` and return the 042aab1 keys and values: run fields from attributes and columns; `statement_source` `recovered` when `statement` is stored else `unavailable`; `verifier_count` = observations for the expectation; results ordered by the `ordinal` attribute with `kind` (from `verifier.<kind>`), `verifier`, `green`, `waived`, `state`, `detail`, `evidence`, `log_path`; a stored `waived` state reads back as `unknown` (its 042aab1 value, beside `waived: true`) and the expectation's `state` comes from `roll_up` over those values; sessions with `copilot`, `session_id`, `session_ref` (resolved now against `copilot_session`), `phase_num` (from role `phase-<n>`); filters `feature_id`/`attempt_id`; ordering `COALESCE(evaluated_at, ingested_at) DESC` preserved (store `evaluated_at` so it can be ordered — a column or attribute you can sort on) | `scripts/session_analytics/expectations.py` |
| 4 | `db.py` `_DDL_FILES` − `011_expectation.sql`; extend the `# 15:` comment; delete `011_expectation.sql`; remove `TBL_EXPECTATION_RUN`, `TBL_EXPECTATION`, `TBL_EXPECTATION_RESULT`, `TBL_EXPECTATION_SESSION` from `constants.py` | `relational/db.py`, `config_data/ddl/postgres/011_expectation.sql`, `constants.py` |
| 5 | `_register.py`: `register_source(C.SOURCE_AUTO_BUILD, AutoBuildLedgerSource)` (ingest skips it via `DEDICATED_RUN_SOURCES`); `TestBuiltinSourcesConform` gains a temp ledger fixture for `auto-build` | `scripts/session_analytics/_register.py`, `scripts/session_analytics/tests/test_contract_sources.py` |
| 6 | Rewrite the table-level assertions in `tests/test_expectations.py` (27 references to the removed `TBL_EXPECTATION*`) against `run`/`run_expectation`/`observation`/`run_agent`; keep every `list_runs`, `summarize`, `normalize_state`, `roll_up` and `IngestStats` assertion as written | `scripts/session_analytics/tests/test_expectations.py` |
| 7 | `test_auto_build_source.py`: `TestAutoBuildLedgerSource` (a temp ledger with two FRs, three verifier results incl. a waived visual and an `exit 1` deterministic, two sessions in phase dirs → one `Run` whose waived visual is an `Observation` with `state` `ExpectationState.WAIVED` while `list_runs` still shows that result as `unknown` with `waived: true`, and with `run_key` `<feature>:<attempt>`, `outcome` and `status` verbatim, two `Expectation`s with `statement_digest` = frozen sha and `statement` `None`, three `Observation`s with `expectation_id`, `state` (`met`/`waived`/`not_met`) and `ordinal`, two `AgentSlot`s with roles `phase-<n>`; `assert_source_conforms` passes), `TestLegacyExpectationTablesGone` (after `apply_ddl` none of the four legacy tables exists; `session-analytics expectations --ledger-root <tmp> --db <temp>` stores one run in `run`) | `scripts/session_analytics/tests/test_auto_build_source.py` |

**Checkpoint US6 (done when):**
- [ ] `python3.11 specs/agentic-records/verify/fr_check.py FR-18` exits 0. Never edit anything under `specs/`, including the checker; test classes go under exactly the paths and names plan.md's verifier table gives
- [ ] `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests/test_auto_build_source.py scripts/session_analytics/tests/test_expectations.py scripts/session_analytics/tests/test_auto_build_runs.py scripts/session_analytics/tests/test_contract_sources.py` passes
- [ ] `grep -rn "TBL_EXPECTATION\|expectation_run\|expectation_result\|expectation_session" scripts/session_analytics --include=*.py --include=*.sql | grep -v /tests/` prints only comments
- [ ] the full command passes: `env PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests packages/agentic-records/tests --deselect scripts/session_analytics/tests/test_export.py::TestParquetRoundTrip`

## US7: benchmark RecordSource, feedback on any entity, judge output as Evaluation (phase 7, FR-19..FR-21)

**Read first:** `specs/agentic-records/plan.md` sections "Phase 7", D17,
D18, D27, D29, "Callers to trace" (`benchmark_result` + `correlate`,
`feedback`, `heuristic_label`/`session_analysis`); the origin snapshot's
transition rows for `benchmark_result`, `feedback`, `heuristic_label`;
`scripts/session_analytics/correlate.py`, `feedback.py`,
`config_data/ddl/postgres/010_feedback.sql`, `002_analytics.sql`
(`heuristic_label`), `006_session_analysis.sql`, `014_session_analysis_mode.sql`.

**Rules for this session:** do not run `git commit`, `git push` or change
branches; do not edit anything under `specs/`; write nothing outside this
repository; never touch the user's home harness directory or its stores —
temp SQLite and temp runs roots only, nothing written in the repository.
No migration code. Named constants (observation names, source ids). Do not
spell the user's home harness path in non-Markdown, non-test files. The
`benchmark_result` rows, the existing feedback functions, routes and
payloads, and the `heuristic_label`/`session_analysis` tables do not
change. `unittest.TestCase`.

| # | Task | File(s) |
|---|------|---------|
| 1 | `sources/benchmark.py`: `BenchmarkRunSource` (`source_id = C.SOURCE_BENCHMARK`, capabilities all `None`, `discover(root)` over `run-record.json` files reusing `correlate`'s parsing, `load(ref)` → `[run_from_record(record)]`) and `run_from_record(record) -> Run` exactly per plan "Phase 7" (observation names as constants in `constants.py`: `OBS_CHECK_TESTS = "check.tests"`, `OBS_CHECK_LINT`, `OBS_CHECK_TYPECHECK`, `OBS_BENCHMARK_ELAPSED = "benchmark.elapsed_seconds"`, `OBS_CHANGE_FILES_CHANGED`, `OBS_CHANGE_LINES_ADDED`, `OBS_CHANGE_LINES_REMOVED`) | `scripts/session_analytics/sources/benchmark.py`, `constants.py` |
| 2 | `correlate.run()`: for each record with a parsed score, `runs.upsert_run(db, run_from_record(record))` in the same transaction as the unchanged `upsert_benchmark_result`; `correlate_links` stays pure; `CorrelationStats` gains `runs_stored` | `scripts/session_analytics/correlate.py` |
| 3 | `_register.py`: register `BenchmarkRunSource`; `TestBuiltinSourcesConform` gains a temp runs-root fixture for `benchmark` | `_register.py`, `tests/test_contract_sources.py` |
| 4 | `010_feedback.sql`: `session_ref` nullable; `target_type VARCHAR(20)`, `target_source_id VARCHAR(120)`, `target_key VARCHAR(400)`; `CHECK (session_ref IS NOT NULL OR target_type IS NOT NULL)`; keep the other CHECKs; index on the three target columns. `db.py`: `_REQUIRED_COLUMNS` += `("feedback", "target_type")`; extend the `# 15:` comment | `config_data/ddl/postgres/010_feedback.sql`, `relational/db.py` |
| 5 | `feedback.py`: `add_feedback_record(db, feedback: Feedback) -> dict` (plan D27: `agent_record` target → resolve the session and call the existing session-level path; other types → validate the target exists where it can be checked — `step` in `agent_step`, `run` in `run`, `observation` by id; `artifact`/`subject` accepted as named — then insert with the target columns; same name/value/source/rationale rules; supersession requires same target and name), `list_feedback_for(db, target) -> list[Feedback]`, `to_contract(row: dict) -> Feedback`. `add_feedback`, `list_feedback`, `current_feedback` keep their SQL results for session-anchored rows | `scripts/session_analytics/feedback.py` |
| 6 | `judge/evaluations.py`: `judge_evaluations(db, session_ref) -> list[Evaluation]` per plan D29 (step target via `agent_step.turn_seq` = the label's turn `sequence_num`; parse statuses from `judge/contracts.py` constants; failed when not `PARSE_OK`) | `scripts/session_analytics/judge/evaluations.py` |
| 7 | `test_benchmark_source.py`: `TestBenchmarkRunSource` (temp runs root with two attempts — one with a session id and full score, one bare with a partial score → two `Run`s with `outcome` verbatim, a `benchmark_task` subject, a slot only for the first, one observation per present score field, `assert_source_conforms` passes), `TestCorrelateStoresRuns` (`correlate.run` on that root stores two `run` rows and the same `benchmark_result` rows as before — compare against a run of the 042aab1 logic captured as explicit expected values in the test) | `scripts/session_analytics/tests/test_benchmark_source.py` |
| 8 | `test_contract_feedback.py`: `TestEntityFeedback` (feedback on a `run`, a `step`, an `observation`, an `artifact` and a `subject`; read back with `list_feedback_for` as equal `Feedback`s; supersession on the same target works and across targets is refused; an `agent_record` target appears in `list_feedback(session_id)`; `source_id=None` refused), `TestLegacyFeedbackUnchanged` (session, turn and tool-call feedback via `add_feedback` return the same dicts as before; entity rows never appear in another session's `list_feedback`; `to_contract` of a legacy turn row targets the matching `step`) | `scripts/session_analytics/tests/test_contract_feedback.py` |
| 9 | `test_contract_evaluations.py::TestJudgeAsEvaluation` (insert one `heuristic_label` row with `parse_status` ok and one failed, and one `session_analysis` row, for an ingested fixture session → three `Evaluation`s, kind `judge`, targets as D29, statuses completed/failed/completed, `judge_model` and `rubric_id` set; the two tables' row counts unchanged) | `scripts/session_analytics/tests/test_contract_evaluations.py` |

**Checkpoint US7 (done when):**
- [ ] `python3.11 specs/agentic-records/verify/fr_check.py FR-19 FR-20 FR-21` exits 0. Never edit anything under `specs/`, including the checker; test classes go under exactly the paths and names plan.md's verifier table gives
- [ ] `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests/test_benchmark_source.py scripts/session_analytics/tests/test_correlate.py scripts/session_analytics/tests/test_contract_feedback.py scripts/session_analytics/tests/test_feedback.py scripts/session_analytics/tests/test_contract_evaluations.py scripts/session_analytics/tests/test_export.py --deselect scripts/session_analytics/tests/test_export.py::TestParquetRoundTrip` passes
- [ ] the full command passes: `env PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests packages/agentic-records/tests --deselect scripts/session_analytics/tests/test_export.py::TestParquetRoundTrip`

## US8: Evaluation — rules 2 and 8, the first evaluators, the evaluation store (phase 8, FR-22..FR-24)

**Read first:** `specs/agentic-records/plan.md` sections "Phase 8", D13,
D25, D28; the origin snapshot sections "Records" (`Metric`, `Finding`,
`Evaluation`), "Protocols" (`Evaluator`), "Rules" (2, 3, 7, 8), "First
sources and evaluators"; `relational/records.py` (phase 4),
`relational/runs.py` (phase 5), `judge/evaluations.py` (phase 7).

**Rules for this session:** do not run `git commit`, `git push` or change
branches; do not edit anything under `specs/`; write nothing outside this
repository; never touch the user's home harness directory or its stores —
temp SQLite only, nothing written in the repository. No third-party import
in `agentic_records`. Thresholds are data (`evaluator-defaults.json`),
metric and finding names are named constants. Do not spell the user's home
harness path in non-Markdown, non-test files. `unittest.TestCase`.

| # | Task | File(s) |
|---|------|---------|
| 1 | `protocols.run_evaluator(evaluator, target, ctx) -> Evaluation` per FR-22: unmet requirement (name not a `Capabilities` field, value not `True`, or a `Run` target with non-empty `requires`) or `human_turns` required with `driver != Driver.HUMAN` → `Evaluation(evaluator_id, evaluator_version=evaluator.version, kind=evaluator.kind, target=ref_of(target), status="not_measurable", inputs_seen={"not_measurable_reason": ..., "capabilities": <comma list of true fields>})` without calling `evaluate`; else `evaluator.evaluate(target, ctx)`. Never reads `kind` | `packages/agentic-records/agentic_records/protocols.py` |
| 2 | `builtin/evaluators.py`: `HeadlessTrajectory` (`evaluator_id` `headless.trajectory`), `HeadlessEfficiency` (`headless.efficiency`), `RunExpectations` (`run.expectations`), exactly per plan D25 and FR-23; `version = CONTRACT_VERSION`; `created_at` from `ctx.get("clock")` when given, else `None` (no wall-clock read inside the evaluator); thresholds from `builtin/evaluator-defaults.json` (`{"headless.efficiency": {"idle_wait_seconds": 60}}`), overridable by `ctx["config"]` | `.../agentic_records/builtin/evaluators.py`, `.../builtin/evaluator-defaults.json` |
| 3 | `builtin/__init__.py`: `BUILTIN_EVALUATORS` (id → class), `register_builtins()` registering them through `agentic_records.registry` (projectors/sinks are added in phase 9); `pyproject.toml` package data covers `builtin/*.json` | `.../agentic_records/builtin/__init__.py`, `packages/agentic-records/pyproject.toml` |
| 4 | `017_evaluation.sql` per plan "Phase 8"; `db.py` `_DDL_FILES` += 017, extend the `# 15:` comment; `constants.py` `TBL_EVALUATION` | `config_data/ddl/postgres/017_evaluation.sql`, `relational/db.py`, `constants.py` |
| 5 | `relational/evaluations.py`: `upsert_evaluation(db, evaluation)` (one current row per `(evaluator_id, target)`; JSON columns via `to_dict`), `list_evaluations(db, target=None) -> list[Evaluation]` | `scripts/session_analytics/relational/evaluations.py` |
| 6 | `session_analytics/evaluate.py`: `evaluate_store(dsn, *, session=None, run=None, clock=None) -> list[Evaluation]` — load records (`records.load_agent_record` over `iter_session_refs`, or one session) and runs (`runs.load_run`, or one run by key), for each registered evaluator whose `applies_to` is true call `run_evaluator`, upsert, then append `judge_evaluations` for the sessions in scope | `scripts/session_analytics/evaluate.py` |
| 7 | `cli.py`: `evaluate` sub-command (`--db/--dsn`, `--session` int, `--run` key, `--out` path; JSON Lines of `to_dict(Evaluation)` to `--out` or stdout); `_register.py` calls `agentic_records.builtin.register_builtins()` | `scripts/session_analytics/cli.py`, `scripts/session_analytics/_register.py` |
| 8 | `test_ar_evaluators.py`: `TestRunEvaluatorRules` (requires unmet because `False`, because `None`, because not a field; `Run` with non-empty requires; `human_turns` with `driver` `automation` and `unknown` → `not_measurable`, no metrics, reason present, `evaluate` not called (spy); `driver` `human` and met → evaluate called; `kind` changes nothing), `TestHeadlessTrajectory` (a record with a repeated command, a twice-written path, one exit-1 result and one result with no outcome → `repeated_commands` 1, `edit_churn` 1, `failures_observed` 1 measured `lower_bound`; all outcomes reported → `yes`; findings carry step evidence), `TestHeadlessEfficiency` (stamped steps 0 s, 30 s, 130 s → one idle wait of 100 s over 60; time per step type from stamped steps only; costs in `credits` and `usd` never summed together; `steps_without_time` counts order-only steps), `TestRunExpectations` (observations met/met → met; met/not_met → not_met; met/waived → waived; unknown/waived → unknown; not_met/waived → not_met; met/unknown → unknown; a waived expectation counts in neither side of `rate`; none → unevaluated; `rate` and its `no` case) | `packages/agentic-records/tests/test_ar_evaluators.py` |
| 9 | `test_contract_evaluations.py` gains `TestEvaluationStore` (upsert twice → one row; `list_evaluations` returns equal records) and `TestEvaluateCommand` (ingest the Claude fixture under `none` into a temp store, store one auto-build run via `runs.upsert_run`, run the `evaluate` command with `--out <tmp>`; every line parses with `from_dict(Evaluation, ...)`; `headless.trajectory` completed for the session; under `code` it is `not_measurable`; `run.expectations` completed for the run; judge evaluations included) | `scripts/session_analytics/tests/test_contract_evaluations.py` |

**Checkpoint US8 (done when):**
- [ ] `python3.11 specs/agentic-records/verify/fr_check.py FR-22 FR-23 FR-24` exits 0. Never edit anything under `specs/`, including the checker; test classes go under exactly the paths and names plan.md's verifier table gives
- [ ] `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q packages/agentic-records/tests/test_ar_evaluators.py scripts/session_analytics/tests/test_contract_evaluations.py` passes
- [ ] the full command passes: `env PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests packages/agentic-records/tests --deselect scripts/session_analytics/tests/test_export.py::TestParquetRoundTrip`

## US9: LogEvent, ProcessDefinition, the default projector and the OCEL 2.0 JSON sink (phase 9, FR-25, FR-26)

**Read first:** `specs/agentic-records/plan.md` sections "Phase 9", D15,
D26a; the spec's Key Entities on `vocab/activities.json`; the origin
snapshot sections "Records" (`EventObject`, `LogEvent`,
`ProcessDefinition`), rules 3 and 6, "First sources and evaluators"
(Projector); `scripts/session_analytics/export.py` and
`ingest/redaction.py` for the #487 per-project export floor helpers
(grep `outbound_mode`, `current_mode`).

**Rules for this session:** do not run `git commit`, `git push` or change
branches; do not edit anything under `specs/`; write nothing outside this
repository; never touch the user's home harness directory or its stores —
temp SQLite and temp output files only, nothing written in the
repository. No third-party import in `agentic_records`. Activity names
come only from `vocab/activities.json`. Event attributes never carry step
text, input or output. Do not spell the user's home harness path in
non-Markdown, non-test files. `unittest.TestCase`.

| # | Task | File(s) |
|---|------|---------|
| 1 | `vocab/__init__.py`: `activity_for_step(step_type, canonical_tool=None)` and `activity_for_observation(name)` (exact, then longest `"<prefix>.*"`, then `"*"`); complete `activities.json` so every emitted activity resolves and each process lists its activities | `.../agentic_records/vocab/__init__.py`, `.../vocab/activities.json` |
| 2 | `builtin/projector.py`: `DefaultProjector` (`projector_id = "default"`, `project(items)`): per `AgentRecord` step one `LogEvent` (id per D26a, activity via canonical tool name, `ts`/`ts_basis` from the step — `None`/`order_only` when unstamped, `actor_type` = step actor, objects: the record, the run `EventObject("run", ...)` when `record.run_key` is set, and that run's subjects when the run is among `items`; `lifecycle` `instant` for steps without duration, `complete` otherwise; attributes per D26a); per `Run` observation one `LogEvent` (ts = `observed_at` with basis `observed`, else `None`/`order_only`; objects: run, subjects, and the observation's target when it is not the run); `default_process_definitions()` from `activities.json` processes; `select_process(events, definition)` per FR-25 | `.../agentic_records/builtin/projector.py` |
| 3 | `builtin/ocel.py`: `Ocel2JsonSink(path)` with `sink_id = "ocel2-json"`; `write(items, *, provenance)` writes `{"objectTypes": [{"name", "attributes": []}], "eventTypes": [{"name", "attributes": [{"name", "type"}]}], "objects": [{"id", "type", "attributes": [], "relationships": []}], "events": [{"id", "type", "time", "attributes": [{"name", "value"}], "relationships": [{"objectId", "qualifier"}]}], "x-provenance": {...}}` with events that have a `ts` only, and returns `{"events_written", "events_without_time", "objects_written", "path"}` | `.../agentic_records/builtin/ocel.py` |
| 4 | `builtin/__init__.py`: `BUILTIN_PROJECTORS` (`"default"` → `DefaultProjector`), `BUILTIN_SINKS` (`"ocel2-json"` → `Ocel2JsonSink`), registered by `register_builtins()`. `Ocel2JsonSink(path=None)`: `write` uses `self.path`, else `provenance["path"]`, else raises `ValueError`, so the zero-argument factory works and the class satisfies `Sink` | `.../agentic_records/builtin/__init__.py`, `ocel.py` |
| 5 | `session_analytics/eventlog.py`: `export_eventlog(dsn, out, *, process=None) -> dict` — load every stored record and run, leave out sessions whose project is now `ingest: off` using the export floor helper (reuse, do not re-implement), project with `DefaultProjector`, filter with `select_process` when `process` names a definition, write with `Ocel2JsonSink`; `cli.py` `eventlog` sub-command (`--db/--dsn`, `--out` required, `--process`), printing the sink's summary as JSON | `scripts/session_analytics/eventlog.py`, `scripts/session_analytics/cli.py` |
| 6 | `test_ar_projector.py`: `TestDefaultProjector` (a record with stamped and unstamped steps, tool calls of mapped and unmapped tools, and a run with subjects and observations → one event per step and observation; objects link record, run and subjects; unstamped → `ts None`, `order_only`; no activity equals any key of `tool-names.json`; no event attribute equals a step's text/input/output), `TestProcessSelection` (`include_ts_basis` default drops `order_only` and `bracketed`; activity set and case object type filter), `TestOcelSink` (write to a temp file; the JSON has the four top-level arrays, every event `id`/`type`/`time`/`relationships` and every relationship's `objectId` names an object; timeless events left out and counted in the summary) | `packages/agentic-records/tests/test_ar_projector.py` |
| 7 | `test_eventlog.py`: `TestEventlogCommand` (ingest the Claude fixture and a native test record into a temp store; `eventlog --out <tmp>/log.json` → valid OCEL document with one event per stamped step; `--process agent` filters), `TestEventlogPrivacyFloor` (configure the fixture's project `ingest: off` through a temp user config as `canary.py`/`test_export.py` do — never the real home — and the session's events are absent) | `scripts/session_analytics/tests/test_eventlog.py` |

**Checkpoint US9 (done when):**
- [ ] `python3.11 specs/agentic-records/verify/fr_check.py FR-25 FR-26` exits 0. Never edit anything under `specs/`, including the checker; test classes go under exactly the paths and names plan.md's verifier table gives
- [ ] `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q packages/agentic-records/tests/test_ar_projector.py packages/agentic-records/tests/test_ar_vocab.py scripts/session_analytics/tests/test_eventlog.py` passes
- [ ] the full command passes: `env PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests packages/agentic-records/tests --deselect scripts/session_analytics/tests/test_export.py::TestParquetRoundTrip`

## US10: the kiro-stream-json source, docs, CHANGELOG (phase 10, FR-27..FR-29)

**Read first:** `specs/agentic-records/plan.md` sections "Phase 10", D8,
D26, D30, D31, D33, D35, D36, "Capabilities table"; the spec's Key Entities
("Capabilities", "Kiro mapping"); the capture and its README:
`specs/agentic-records/origin/captures/kiro-cli-3.8.1-stream-json.jsonl`
and `specs/agentic-records/origin/captures/README.md` (read every line of
the capture — the source is derived from these bytes, not from any
description); `scripts/session_analytics/adapters/claude_code.py` as the
shape of an adapter module; `scripts/session_analytics/README.md`
(headings), `CHANGELOG.md` (top), `docs/repo-structure.md`.

**Rules for this session:** do not run `git commit`, `git push` or change
branches; do not edit anything under `specs/` (read the capture there,
copy it, never modify it); write nothing outside this repository; never
touch the user's home harness directory or its stores — temp SQLite only.
Facts the capture does not show are `None`, never `False`; credits are
never converted. Named constants. Do not spell the user's home harness
path in non-Markdown, non-test files (Markdown may). `unittest.TestCase`.

| # | Task | File(s) |
|---|------|---------|
| 1 | Copy the capture byte for byte to the fixture path (e.g. `cp`), no edit | `scripts/session_analytics/tests/fixtures/kiro_stream_json/run-1/events.jsonl` |
| 2 | `adapters/kiro_stream_json.py`: `KiroStreamJsonSource` — a native `RecordSource` (`source_id = C.SOURCE_KIRO_STREAM_JSON`, `contract_version = CONTRACT_VERSION`, capabilities exactly the spec's Kiro list), `discover(root, *, since=None)` and `load(ref)` implementing plan D26 in full; `kind = Kind.HEADLESS`, `kind_basis = "stream-json output implies --no-interactive (kiro-cli 3.8.1, chat --help)"` (a module constant), `driver = Driver.UNKNOWN` (plan D31); event-type, update-kind and meta-kind strings as module constants; never raises on a bad line; `register()` calling `session_analytics.registry.register_source` | `scripts/session_analytics/adapters/kiro_stream_json.py` |
| 3 | `constants.py` `SOURCE_KIRO_STREAM_JSON = "kiro-stream-json"`; `_register.py` registers it and replaces the comment "Kiro is NOT an adapter here — Kiro ingestion is already handled by the upstream kiro-analyzer…" with: a generic stream-json source ships here; harness-specific Kiro sources stay in their consumer and register through entry points | `constants.py`, `_register.py` |
| 4 | `vocab/tool-names.json` += `"execute": "bash"` (no other addition) | `packages/agentic-records/agentic_records/vocab/tool-names.json` |
| 5 | `config_data/defaults.json` `sources` += `"kiro-stream-json": null`; check `config.py` accepts the key; run `bash scripts/generate-config-reference.sh` to regenerate `docs/configuration-reference.md`; `bash scripts/generate-config-reference.sh --check` passes | `scripts/session_analytics/config_data/defaults.json`, `docs/configuration-reference.md` |
| 6 | `TestBuiltinSourcesConform`: the Kiro fixture dir for `kiro-stream-json`. `test_ar_vocab.py::TestToolNames` expected dict gains `"execute": "bash"` | `scripts/session_analytics/tests/test_contract_sources.py`, `packages/agentic-records/tests/test_ar_vocab.py` |
| 7 | `test_adapter_kiro_stream_json.py`: `TestKiroFixtureIsTheCapture` (sha256 of fixture == sha256 of the capture under `specs/agentic-records/origin/captures/`), `TestKiroRecord` (every value FR-27 lists, including `kind`, `kind_basis` and `driver`; plus `status`/`stop_reason` verbatim, `attributes` hold `kiro.mode` `vibe` and `kiro.model_option` `auto`, `model is None`, the two stamped steps are `2026-12-08T02:29:09.378Z` and `2026-12-08T02:29:17.165Z`, `started_at`/`ended_at` equal them, every tool step `ts is None` with `order_only`, `tool_name_raw` values `read`, `execute`×4, `edit`, results' native `status` attribute `completed`×5 and `failed`×1), `TestKiroCapabilities` (exact twelve values), `TestKiroRobustness` (a temp copy with a JSON-string line, a JSON array line, a truncated line and an unknown event type appended → loads, `kiro.skipped_lines` 3, `kiro.unrecognized_events` 1, no exception, no warning), `TestKiroIngest` (FR-28: `ingest(copilots=["kiro-stream-json"], root=<fixture dir>, dsn=<temp>)` → one session, 2 turns, 6 tool calls, 6 results, 2 `is_error IS NULL`, `error_count` 1, `agent_step` count == number of steps, 0 `thread_member` rows, `assertNoLogs` WARNING) | `scripts/session_analytics/tests/test_adapter_kiro_stream_json.py` |
| 8 | `packages/agentic-records/README.md`: what the package is, `CONTRACT_VERSION` 0.1.0 and the versioning rule (0.x unstable; minor adds optional fields), the eight rules (one line each), the layout, offline install (`python3.11 -m pip install --no-index --no-deps --no-build-isolation ./packages/agentic-records` from the repo root), registering a source through an entry point (an `entry_points.txt` example), the conformance kit, and plainly the limit of plan D33: rule 8 is enforced by `run_evaluator` for contract evaluators only, and Session Analytics' legacy judge KPIs are not gated on `driver` | `packages/agentic-records/README.md` |
| 9 | `scripts/session_analytics/README.md`: new section `## Record contract (agentic-records, #583)` (what moved; sources and their capabilities with `session-analytics list`; the Studio rule; rule 7 and why `headless.trajectory` is not measurable under `code`; the store is at schema 15 and an existing store must be recreated — delete the SQLite file or drop the Postgres schema — then `session-analytics ingest --full`, there is no migration; `evaluate` and `eventlog` with examples; the Kiro root setting `sources."kiro-stream-json"`); add `evaluate` and `eventlog` to "Commands"; update the Expectations, Auto-build runs, Correlate, Feedback and Session threads sections where they name removed tables, `auto_build_verdict` or `exposes_turn_identity` | `scripts/session_analytics/README.md` |
| 10 | `CHANGELOG.md` `[Unreleased]` `### Added`: one entry for agentic-records (#583) — package, records, rules, registry with entry points, sources incl. `kiro-stream-json`, evaluators, `evaluate`, `eventlog`, both defects fixed, and the plain statement that rule 8 applies to contract evaluators only while the legacy judge KPIs are not gated on `driver` — and under `### Changed`: the store schema 15 requires recreating the store and `ingest --full`. `docs/repo-structure.md`: a `packages/` entry with `agentic-records/` and a one-line description | `CHANGELOG.md`, `docs/repo-structure.md` |
| 11 | `test_contract_docs.py::TestContractDocs`: the SA README contains the section heading, the phrases `ingest --full` and "no migration" (case-insensitive) in that section, and `evaluate` and `eventlog`; the package README contains `0.1.0`, `--no-index` and the eight rule numbers; `CHANGELOG.md`'s `[Unreleased]` block (up to the next `## [`) contains `#583`; `docs/repo-structure.md` contains `agentic-records`; the smoke workflow contains `packages/agentic-records/**`, `python-version: '3.11'` and `discover -s packages/agentic-records/tests` | `scripts/session_analytics/tests/test_contract_docs.py` |
| 12 | Run and fix anything this feature broke: `bash tests/test-shared-structure.sh`, `bash scripts/check-doc-accuracy.sh`, `bash scripts/generate-config-reference.sh --check`, `bash scripts/validate-spec.sh --all` | — |

**Checkpoint US10 (done when):**
- [ ] `python3.11 specs/agentic-records/verify/fr_check.py FR-27 FR-28 FR-29` exits 0, and so does `python3.11 specs/agentic-records/verify/fr_check.py FR-1 FR-2 FR-3 FR-4 FR-5 FR-6 FR-7 FR-8 FR-9 FR-10 FR-11 FR-12 FR-13 FR-14 FR-15 FR-16 FR-17 FR-18 FR-19 FR-20 FR-21 FR-22 FR-23 FR-24 FR-25 FR-26 FR-27 FR-28 FR-29`. Never edit anything under `specs/`, including the checker; test classes go under exactly the paths and names plan.md's verifier table gives
- [ ] `env PYTHONDONTWRITEBYTECODE=1 PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests/test_adapter_kiro_stream_json.py scripts/session_analytics/tests/test_contract_sources.py scripts/session_analytics/tests/test_contract_docs.py packages/agentic-records/tests/test_ar_vocab.py` passes
- [ ] the four scripts of task 12 exit 0
- [ ] every FR verifier in plan.md "Requirement → verifier → phase" passes
- [ ] the full command passes: `env PYTHONPATH=scripts:packages/agentic-records:. python3.11 -m pytest -p no:dash -p no:cacheprovider -q scripts/session_analytics/tests packages/agentic-records/tests --deselect scripts/session_analytics/tests/test_export.py::TestParquetRoundTrip`
