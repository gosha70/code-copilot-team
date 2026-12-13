"""Example: a CI harness's own RecordSource, depending on agentic-records only.

Reads one JSON file per CI job. The shape is invented for this example; yours
will differ, and only ``load`` has to know it:

{"job": "job-42", "ticket": "ACME-7", "outcome": "merged",
 "agents": [{"id": "producer", "role": "producer", "steps": [
     {"seq": 0, "type": "tool_call", "tool": "shell", "call_id": "c1",
      "input": {"command": "pytest"}, "ts": "2026-12-11T10:00:05Z"}]}],
 "checks": {"unit_tests": {"passed": true, "at": "2026-12-11T10:01:45Z"}}}
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Optional, Union

from agentic_records import CONTRACT_VERSION
from agentic_records.model import (
    ENTITY_AGENT_RECORD,
    ENTITY_RUN,
    ActorType,
    AgentRecord,
    AgentSlot,
    Authority,
    Capabilities,
    Driver,
    EntityRef,
    Kind,
    Observation,
    Run,
    Step,
    StepType,
    Subject,
    TimeBasis,
)
from agentic_records.protocols import RecordRef

SOURCE_ID = "acme-ci"

# What the job file can show: True, False, or None for "not established".
CAPABILITIES = Capabilities(
    human_turns=False, prompt=None, tool_input=True, tool_output=None,
    tool_exit_status=None, tool_duration=None, thinking=None, tokens=None,
    cost=None, timestamps=True, turn_identity=None, delegation=None,
)


def _step(step: dict) -> Step:
    step_type, ts = StepType(step["type"]), step.get("ts")
    return Step(
        seq=step["seq"],
        type=step_type,
        # The job runner writes the prompt and runs the tool; the agent does the rest.
        actor=ActorType.SCRIPT if step_type in (StepType.PROMPT, StepType.TOOL_RESULT) else ActorType.AGENT,
        # A step the file gives no time for is order_only: never invent one.
        ts=ts,
        ts_basis=TimeBasis.ORDER_ONLY if ts is None else TimeBasis.OBSERVED,
        tool_name_raw=step.get("tool"),
        call_id=step.get("call_id"),
        input=step.get("input"),
        is_error=step.get("is_error"),
    )


class AcmeCiSource:
    source_id = SOURCE_ID
    contract_version = CONTRACT_VERSION
    capabilities = CAPABILITIES

    def discover(self, root: Optional[Path], *, since: Optional[str] = None) -> list[RecordRef]:
        if root is None:
            return []
        return [RecordRef(SOURCE_ID, path.stem, (path,), path.stat().st_mtime)
                for path in sorted(Path(root).glob("*.json"))]

    def load(self, ref: RecordRef) -> list[Union[Run, AgentRecord]]:
        job = json.loads(ref.source_files[0].read_text(encoding="utf-8"))
        records, slots = [], []
        for position, agent in enumerate(job["agents"]):
            native_id = f"{job['job']}/{agent['id']}"
            records.append(AgentRecord(
                source_id=SOURCE_ID, native_id=native_id,
                kind=Kind.HEADLESS, kind_basis="started by the CI job runner",
                driver=Driver.AUTOMATION, capabilities=CAPABILITIES,
                steps=tuple(_step(s) for s in agent["steps"]),
                role=agent["role"], run_key=job["job"],
            ))
            slots.append(AgentSlot(EntityRef(ENTITY_AGENT_RECORD, SOURCE_ID, native_id), agent["role"], position))
        run_ref = EntityRef(ENTITY_RUN, SOURCE_ID, job["job"])
        run = Run(
            source_id=SOURCE_ID, run_key=job["job"], workflow="acme-ci-review",
            agents=tuple(slots), subjects=(Subject("ticket", job["ticket"]),),
            outcome=job["outcome"],
            # A check without "at" stays on the run but not in an event log,
            # which holds only events with a time.
            observations=tuple(
                Observation(run_ref, f"check.{name}", check["passed"], Authority.PIPELINE,
                            observed_at=check.get("at"))
                for name, check in job["checks"].items()
            ),
        )
        return [run, *records]
