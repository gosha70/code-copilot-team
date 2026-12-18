# agentic-records

A versioned record contract for agent harnesses: **agent records** (one agent
execution, as an ordered list of steps), **runs** (a unit of work over one or
more records), expectations, observations, feedback, evaluations and event-log
events, with the protocols a source, evaluator, projector, sink and judge
implement. Records and rules only: no storage, no third-party dependency
(standard library, Python 3.11 or later).

It is the contract [Session Analytics](https://github.com/gosha70/code-copilot-team/tree/master/scripts/session_analytics)
reads and writes, published on its own so another harness can produce records
Session Analytics understands, or consume them, without importing Session
Analytics. The design is [issue #583](https://github.com/gosha70/code-copilot-team/issues/583);
what changed in each version is in the
[changelog](https://github.com/gosha70/code-copilot-team/blob/master/CHANGELOG.md).

## Install

```bash
python -m pip install agentic-records
```

It needs Python 3.11 or later and installs nothing else. In a project that
depends on it, pin the exact version, `agentic-records==0.1.1`: the contract is
0.x, so a minor version can change what conforms.

The same wheel is attached to the GitHub release
[`agentic-records-v0.1.1`](https://github.com/gosha70/code-copilot-team/releases/tag/agentic-records-v0.1.1),
whose notes give its SHA-256; PyPI carries that file unchanged. An install from
the git tag builds its own copy instead:

```bash
python -m pip install "git+https://github.com/gosha70/code-copilot-team@agentic-records-v0.1.1#subdirectory=packages/agentic-records"
```

Replacing an installed copy of the same version, with a rebuilt wheel or a git
pin moved to another commit, needs `--force-reinstall`: without it pip keeps
the copy it has, and the git form says nothing.

To build it from a checkout without a package index, see *Install from a
checkout, offline* below.

## Quick start

Describe one agent execution as a record, evaluate it with a built-in
evaluator, and write it as an OCEL 2.0 event log for process-mining tools:

```python
from pathlib import Path

from agentic_records.builtin.evaluators import HeadlessTrajectory
from agentic_records.builtin.ocel import Ocel2JsonSink
from agentic_records.builtin.projector import DefaultProjector
from agentic_records.model import (
    ActorType, AgentRecord, Capabilities, Driver, Kind, Step, StepType, TimeBasis,
)
from agentic_records.protocols import run_evaluator

# What your harness's logs can show: True, False, or None for "not known".
caps = Capabilities(
    human_turns=False, prompt=True, tool_input=True, tool_output=True,
    tool_exit_status=True, tool_duration=None, thinking=None, tokens=None,
    cost=None, timestamps=True, turn_identity=None, delegation=None,
)
seen = TimeBasis.OBSERVED  # the log stamped these times; never invent one
record = AgentRecord(
    source_id="my-ci", native_id="job-42/producer",
    kind=Kind.HEADLESS, kind_basis="started by the CI job runner",
    driver=Driver.AUTOMATION, capabilities=caps,
    steps=(
        Step(0, StepType.PROMPT, ActorType.SCRIPT, ts="2026-12-11T10:00:00Z",
             ts_basis=seen, text="Make the failing test pass"),
        Step(1, StepType.TOOL_CALL, ActorType.AGENT, ts="2026-12-11T10:00:05Z",
             ts_basis=seen, tool_name_raw="shell", call_id="c1",
             input={"command": "pytest"}),
        Step(2, StepType.TOOL_RESULT, ActorType.SCRIPT, ts="2026-12-11T10:01:40Z",
             ts_basis=seen, call_id="c1", exit_status=1, is_error=True),
    ),
)

evaluation = run_evaluator(HeadlessTrajectory(), record, {"clock": "2026-12-11T12:00:00Z"})
print(evaluation.status, {m.name: m.value for m in evaluation.metrics})

sink = Ocel2JsonSink(Path("events.ocel.json"))
print(sink.write(DefaultProjector().project([record]), provenance={})["events_written"])
```

It prints `completed {'repeated_commands': 0, 'edit_churn': 0, 'failures_observed': 1}`
and `3`: the failed `pytest` is counted, and the three steps are the three
events in `events.ocel.json`. `Capabilities` says what the log can show; an
evaluator that needs something a record cannot show returns `not_measurable`,
never a number (rule 2 below).

## Contract version

`CONTRACT_VERSION` is **0.1.1** (`agentic_records.CONTRACT_VERSION`). It
follows semantic versioning. The package's own version is the same, each
packaged JSON Schema carries it as `x-contract-version`, and so does the
`version` key of `vocab/activities.json`; `vocab/tool-names.json` has no version
key.

- **0.x is unstable.** Nothing is promised across a 0.x minor version beyond
  what the conformance kit checks for that version.
- A minor version adds optional fields only; a major version is breaking.
- A source's `contract_version` is compatible with this package when the major
  version matches and, while the major version is 0, the minor matches too.

## The eight rules

1. **None means "not provided"; `0` and `False` mean provided.** Never coerce one into the other.
2. **Every source declares `Capabilities`.** An evaluator whose `requires` is not met returns `not_measurable`, never a number.
3. **A timestamp is never fabricated.** A step without one is `order_only`, and a projector leaves it out of duration figures and counts it.
4. **Native outcomes, statuses and stop reasons are stored verbatim.** Normalising them belongs to evaluators.
5. **Lineage comes from native identifiers.** Anything else is marked `heuristic`; detection runs only for records whose `turn_identity` capability is `True`.
6. **Raw tool names are kept.** Canonical tool names and activity names come from the data files in `agentic_records/vocab/`, not from code.
7. **Redaction belongs to the consumer, before its first write.** A consumer recomputes `Capabilities` after redaction; under the `code` mode `tool_input` and `tool_output` become `False`.
8. **`kind` says how the agent was started; `driver` says who supplied the input.** Human-interaction metrics require `driver == human`; nothing else is inferred from `kind`.

### The limit of rule 8 in Session Analytics

`protocols.run_evaluator()` enforces rule 8 (and rule 2) for every contract
`Evaluator`. Session Analytics' existing judge KPIs (`judge/kpis.py`) are not
contract evaluators and are **not** gated on `driver`: a Claude Code session,
whose driver is `unknown`, still gets them. Rule 8 therefore holds for
contract evaluators only until those KPIs are moved onto the contract.

## Layout

| Path | What it is |
|---|---|
| `agentic_records/model.py` | The records, enums, `to_dict` / `from_dict`, `ref_of`, `step_key`. |
| `agentic_records/protocols.py` | `RecordSource`, `Evaluator`, `Projector`, `Sink`, `Judge`, and `run_evaluator`. |
| `agentic_records/registry.py` | Registering components, and loading them from entry points. |
| `agentic_records/compat.py` | Conversion between the legacy session shapes and records. |
| `agentic_records/testing.py` | The conformance kit and sample records. |
| `agentic_records/vocab/` | `tool-names.json` and `activities.json`, data files (only `activities.json` carries a `version`). |
| `agentic_records/schemas/` | JSON Schemas (`*.v1.json`) of the record types. |
| `agentic_records/builtin/` | The default evaluators, the `default` projector and the OCEL 2.0 JSON sink. |
| [`examples/`](https://github.com/gosha70/code-copilot-team/tree/agentic-records-v0.1.1/packages/agentic-records/examples) | A worked source for a harness outside this repository; not in the wheel. |
| `tests/` | The package's own tests (`tests/test_ar_*.py`). |

## Install from a checkout, offline

Build a wheel with an interpreter that has `setuptools` and `wheel` (they are
build tools, not dependencies of the package), then install the wheel without
an index. Run from the root of a checkout of
[the repository](https://github.com/gosha70/code-copilot-team) at the release
you want, for this one `git checkout agentic-records-v0.1.1`; the build happens
in a copy so the checkout receives no build output:

```bash
WORK="$(mktemp -d)"
cp -R packages/agentic-records "$WORK/src"
python3.11 -m pip wheel --no-index --no-deps --no-build-isolation -w "$WORK/wheels" "$WORK/src"
python3.11 -m venv "$WORK/venv"
"$WORK/venv/bin/python" -m pip install --no-index --no-deps "$WORK"/wheels/agentic_records-*-py3-none-any.whl
"$WORK/venv/bin/python" -c "import agentic_records; print(agentic_records.CONTRACT_VERSION)"
```

The last line prints the checkout's version, `0.1.1` at that tag. This is what the package's install test does
(`tests/test_ar_install.py`). Inside this repository nothing needs installing:
Session Analytics puts `packages/agentic-records` on its import path when the
package is not installed.

## Writing a source for your harness

[`examples/acme_ci_records.py`](https://github.com/gosha70/code-copilot-team/blob/agentic-records-v0.1.1/packages/agentic-records/examples/acme_ci_records.py)
is a complete source for an invented CI harness: it turns one JSON file per job
into a `Run` (the job, its ticket and its check results) and one `AgentRecord`
per agent. It depends on `agentic-records` and the standard library only.
[`tests/test_ar_example.py`](https://github.com/gosha70/code-copilot-team/blob/agentic-records-v0.1.1/packages/agentic-records/tests/test_ar_example.py)
runs it through the conformance kit, the built-in evaluators and the event log,
and is the shape to copy for your own source's test.

1. Install `agentic-records` (`pip install agentic-records`, or the offline wheel above).
2. Write the class: `discover(root)` finds your files, `load(ref)` turns one
   into records. Declare in `Capabilities` only what your files show, and give a
   step a time only when they hold one.
3. Check it with the conformance kit (below).
4. Declare it in your own distribution's `pyproject.toml`:

```toml
[project.entry-points."agentic_records.sources"]
acme-ci = "acme_ci_records:AcmeCiSource"
```

Install your distribution in the interpreter that runs Session Analytics: the
launcher takes `scripts/session_analytics/.venv`, else the repository's `.venv`,
else `python3`. `session-analytics list` then shows the source, and this ingests
your files:

```bash
./scripts/session-analytics ingest --copilot acme-ci --root path/to/jobs
```

You do not need Session Analytics to use the records. The built-in evaluators,
the default projector and the OCEL 2.0 sink are in this package:

```python
from pathlib import Path
from acme_ci_records import AcmeCiSource
from agentic_records.builtin.ocel import Ocel2JsonSink
from agentic_records.builtin.projector import DefaultProjector

source, root = AcmeCiSource(), Path("path/to/jobs")
items = [item for ref in source.discover(root) for item in source.load(ref)]
Ocel2JsonSink(Path("events.ocel.json")).write(DefaultProjector().project(items), provenance={})
```

An event log holds only events with a time. **An observation reaches the OCEL
file only with an `observed_at` time**, and a step only with a `ts`: one without
is left out, by design (rule 3), and counted in the `events_without_time` that
`write()` returns. If your check results are missing from the file, give them
the time they were observed.

## Registering a source from another package

A harness ships its own source in its own distribution and declares it as an
entry point; nobody edits Session Analytics. The groups are
`agentic_records.sources`, `agentic_records.evaluators`,
`agentic_records.projectors` and `agentic_records.sinks`, and the entry point's
name is the component's id:

```ini
[agentic_records.sources]
my-harness = my_harness.records:MyHarnessSource
```

The value is a class or factory taking no arguments. `register_source(id,
factory)` and the other `register_*` functions register in code; a duplicate id
raises.

**Entry points load third-party code.** `load_entry_points()` imports whatever
the installed distributions declare, into the process that calls it. In
Session Analytics that is the CLI, the API server and the MCP server. Install
only plugins you trust; a plugin that fails to load is logged and listed by
`entry_point_errors()`, it does not stop the others. A plugin source that loads
but cannot be used (its factory raises, it declares no `Capabilities`, or its
`source_id` is not its id) is skipped by `list_sources()` and `usable_source()`,
logged by entry point and exception class, and listed as `available: false`
with its `reason`; a built-in with the same defect still raises.

## Conformance kit

```python
from pathlib import Path
from agentic_records.testing import assert_source_conforms

summary = assert_source_conforms(MyHarnessSource(), Path("path/to/fixtures"))
```

`assert_source_conforms(source, root)` discovers and loads everything the
source yields under `root` and checks it against the contract: the protocol
members, a compatible `contract_version`, declared capabilities (each `True`,
`False` or `None`, and no record claiming more than its source), strictly
increasing step numbers, a timestamp exactly when `ts_basis` is not
`order_only` and then an ISO-8601 time with a time of day, every tool result paired with a call and no call resulted twice (a conforming
source yields at most one `tool_result` per `tool_call`; a consumer tolerates a
second, `compat.group_turns` pairing only the first),
enum fields holding enum members (not their string values), scalar attributes, and a
`to_dict` / `from_dict` round trip. A violation is an `AssertionError` that
names the rule; the call returns a summary of what it found
(`refs`, `agent_records`, `runs`, `steps`). `sample_records()` returns one
instance of every record type for your own tests.

## Tests

From the repository root:

```bash
PYTHONPATH=packages/agentic-records python3.11 -B -m unittest discover -s packages/agentic-records/tests
```

The install test needs `setuptools` and `wheel` importable in that interpreter
and fails, naming the missing module, when they are not.
