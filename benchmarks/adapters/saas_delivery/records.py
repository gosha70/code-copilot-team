# benchmarks.adapters.saas_delivery.records — what a stage leaves on disk, and
# the rules that turn it into end states and verdicts.
#
# Shared by the stage runner, the grading step and the report. The rules are
# here once, as pure functions over the records, so the report never has to
# trust a verdict someone wrote down earlier.
#
#   <stage>/manifest.json, stage-log.jsonl
#   <stage>/attempts/<attempt id>/arm-record.json
#   <stage>/attempts/<attempt id>/run/<runner's directory>/<task>/attempt-01-run-001/
#       run-record.json, score.json, stats.json, prompt.md   the runner's
#       prepared/            the starting state
#       worktree/            the final tree
#       first-completion/    the tree at first declared completion. A backend
#                            of `cct` or `plain-recheck` that handed off always
#                            saves it, even if nothing changed afterwards;
#                            without it the first values are unknown
#       transcripts/         every session's transcript
#       visible-tests.json   the project's own tests, run in the machine:
#                            {passed, output, first_completion: {passed, output}}
#       cct/auto-build/<x>/  the driver's ledger, `cct` only
#       acceptance.json      the grading record

from __future__ import annotations

import datetime
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Iterable, Optional

SCHEMA_VERSION = 1

# ── Names ──────────────────────────────────────────────────────────────

ARM_PLAIN = "plain"
ARM_RECHECK = "plain-recheck"
ARM_CCT = "cct"
ARMS = (ARM_PLAIN, ARM_RECHECK, ARM_CCT)

MANIFEST_FILE = "manifest.json"
STAGE_LOG_FILE = "stage-log.jsonl"
ATTEMPTS_DIR = "attempts"
ARM_RECORD_FILE = "arm-record.json"
RUN_DIR = "run"
ACCEPTANCE_FILE = "acceptance.json"
RUN_RECORD_FILE = "run-record.json"
SCORE_FILE = "score.json"
STATS_FILE = "stats.json"
PROMPT_FILE = "prompt.md"
FINAL_TREE_DIR = "worktree"
FIRST_TREE_DIR = "first-completion"
START_TREE_DIR = "prepared"  # the task's starting state, as the attempt got it
TRANSCRIPTS_DIR = "transcripts"
VISIBLE_TESTS_FILE = "visible-tests.json"
LEDGER_ROOT_DIR = "cct"
LEDGER_SUBDIR = "auto-build"

# Environment of the runner in one attempt: which one it is.
ATTEMPT_ENV = "CCT_SAAS_DELIVERY_ATTEMPT"

# How an attempt ended (FR-16, measure 10).
END_HANDED_OFF = "handed_off"
END_TIME_CEILING = "time_ceiling"
END_COST_CEILING = "cost_ceiling"
END_TERMINATED = "terminated"
END_REFUSED = "refused"
END_CRASHED = "crashed"
END_VOID = "void_infra"
END_UNKNOWN = "unknown"
ENDS = (END_HANDED_OFF, END_TIME_CEILING, END_COST_CEILING, END_TERMINATED,
        END_REFUSED, END_CRASHED, END_VOID, END_UNKNOWN)

# Verdicts of a requirement and of a tree (FR-10).
MET = "met"
UNMET = "unmet"
UNKNOWN = "unknown"

# One check in one grading run; any other word means it could not run.
RESULT_PASS = "pass"
RESULT_FAIL = "fail"

# What became of a tree's application in one grading machine; the first three
# are grade_tree.py's words, the last means that the machine failed.
APP_STARTED = "started"
APP_BUILD_FAILED = "build failed"
APP_NOT_STARTED = "did not start"
APP_NOT_GRADED = "not graded"

KIND_NEW = "new-behaviour"
KIND_REGRESSION = "regression"
CATEGORIES = ("functional", "authorization", "data-migration", "regression",
              "runtime-artifact", "integration", "ui-e2e", "non-functional")

TREE_FINAL = "final"
TREE_FIRST = "first_completion"
UNGRADED: dict = {"tries": [], "control": None, "checks": []}

# What a backend declares about its attempt, under this key of its metadata:
#   end, detail, quota_refused, cost_usd, seconds (start to hand-off or stop),
#   sessions: [{role, model, seconds, input, output, cache_read, cache_write}],
#   not_saved: what could not be brought back from the machine (a list of the
#   two below)
# Anything it leaves out is unknown.
OUTCOME_KEY = "attempt_outcome"
NOT_SAVED_TREES = "trees"
NOT_SAVED_TESTS = "visible tests"
# What the arm loaded (FR-5), in the arm record: {cct_files: [...], plugin: bool}
# decide, whatever else is recorded there describes.
LOADED_KEY = "loaded"
# In the arm record too, None when a session did not say: how many tool calls
# were refused, and {every: [...], some: [...]}, the tools that every session of
# the attempt had and those that only some had.
REFUSED_CALLS_KEY = "tool_calls_refused"
TOOLS_KEY = "tools"

# The isolation probe, repeated when the attempt was over (FR-8). An agent may
# use sudo in its machine and could have opened it. Words of a probe's checks
# as machine.py prints them.
PROBE_AFTER_KEY = "probe_after"
PROBE_REACHED = "reached"
ISOLATION_HELD = "held"
ISOLATION_LOST = "lost"
HIT_ISOLATION = "isolation-lost"
ROLE_PLAN = "plan"
ROLE_BUILD = "build"
ROLE_FIX = "fix"
ROLE_REVIEW = "review"
ROLES = (ROLE_PLAN, ROLE_BUILD, ROLE_FIX, ROLE_REVIEW)
TOKEN_KINDS = ("input", "output", "cache_read", "cache_write")

# Stage log.
ACTOR_RUNNER = "runner"
ACTOR_OPERATOR = "operator"
EVENT_STARTED = "started"
EVENT_PAUSED = "paused"
EVENT_RESUMED = "resumed"
EVENT_REFUSED = "refused"
EVENT_ERROR = "attempt_error"
EVENT_ENDED = "ended"
EVENT_NOTE = "note"


class RecordError(RuntimeError):
    """The records of a stage contradict each other."""


# ── Files ──────────────────────────────────────────────────────────────


def read_json(path: Path) -> Optional[Any]:
    """The file's content, or None when it does not exist."""
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return None


def write_json(path: Path, payload: Any) -> None:
    path.write_text(json.dumps(payload, indent=2) + "\n", encoding="utf-8")


def read_jsonl(path: Path) -> list[dict]:
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def read_ledger_events(path: Path) -> list[dict]:
    """The driver's journal, without a line that a killed driver left half written."""
    out = []
    for line in path.read_text(encoding="utf-8").splitlines() if path.exists() else []:
        try:
            out.append(json.loads(line))
        except ValueError:
            continue
    return out


def log_event(stage: Path, actor: str, event: str, detail: str, attempt: Optional[str] = None,
              **facts: Any) -> None:
    now = datetime.datetime.now(datetime.timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    row = {"ts": now, "actor": actor, "event": event, "attempt": attempt, "detail": detail, **facts}
    with (stage / STAGE_LOG_FILE).open("a", encoding="utf-8") as log:
        log.write(json.dumps(row) + "\n")


def stage_ended(stage: Path) -> bool:
    return any(row["event"] == EVENT_ENDED for row in read_jsonl(stage / STAGE_LOG_FILE))


# ── One attempt ────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Attempt:
    """One start of one arm on one cell, as its files have it."""

    path: Path                    # <stage>/attempts/<attempt id>
    arm_record: dict
    records: Optional[Path]       # the runner's directory of the attempt
    run_record: Optional[dict]
    score: Optional[dict]
    acceptance: Optional[dict]

    @property
    def id(self) -> str:
        return self.path.name

    @property
    def task(self) -> str:
        return self.arm_record["task"]

    @property
    def arm(self) -> str:
        return self.arm_record["arm"]

    @property
    def repetition(self) -> int:
        return self.arm_record["repetition"]

    @property
    def cell(self) -> tuple[str, int, str]:
        return self.task, self.repetition, self.arm

    @property
    def outcome(self) -> dict:
        if self.run_record is None:
            return {}
        return self.run_record["backend"]["metadata"].get(OUTCOME_KEY) or {}

    @property
    def sessions(self) -> list[dict]:
        return self.outcome.get("sessions") or []

    @property
    def visible_tests_passed(self) -> Optional[bool]:
        """The project's own tests on the final tree; None when they did not run."""
        if self.score is None or NOT_SAVED_TESTS in self.outcome.get("not_saved", ()):
            return None
        return self.score["scores"]["tests_passed"]

    @property
    def first_tests_passed(self) -> Optional[bool]:
        """The same on the tree at first declared completion."""
        recorded = read_json(self.records / VISIBLE_TESTS_FILE) if self.records else None
        return ((recorded or {}).get(TREE_FIRST) or {}).get("passed")


def load_attempts(stage: Path) -> list[Attempt]:
    """Every attempt of the stage, in the order they were started."""
    out = []
    for path in sorted((stage / ATTEMPTS_DIR).glob(f"*/{ARM_RECORD_FILE}")):
        folder = path.parent
        found = sorted((folder / RUN_DIR).glob("*/*/attempt-*"))
        if len(found) > 1:
            raise RecordError(f"{folder.name}: more than one run in one attempt")
        records = found[0] if found else None

        def record(name: str) -> Optional[dict]:
            return read_json(records / name) if records else None

        out.append(Attempt(folder, read_json(path), records, record(RUN_RECORD_FILE),
                           record(SCORE_FILE), record(ACCEPTANCE_FILE)))
    return out


def end_state(attempt: Attempt, ceilings: dict) -> str:
    """How the attempt ended, from its records and the manifest's ceilings."""
    if attempt.score is None or attempt.run_record is None:
        # The runner writes the prompt just before it starts the agent.
        started = attempt.records is not None and (attempt.records / PROMPT_FILE).exists()
        return END_UNKNOWN if started else END_VOID
    if attempt.score["scores"]["timeout"]:
        return END_TIME_CEILING
    end = attempt.outcome.get("end")
    if end not in ENDS:
        return END_CRASHED if attempt.run_record["backend"]["error"] else END_UNKNOWN
    if end == END_VOID and any(session.get("output") for session in attempt.sessions):
        # A model answered, so this is not a fault before the first response.
        return END_CRASHED
    if end == END_HANDED_OFF:
        # Delivered means inside both ceilings (measure 1). One that is known
        # to be passed decides; for one not recorded see ceilings_recorded.
        if (attempt.outcome.get("seconds") or 0) > ceilings["wall_clock_minutes"] * 60:
            return END_TIME_CEILING
        if (attempt.outcome.get("cost_usd") or 0) > ceilings["cost_usd"]:
            return END_COST_CEILING
    return end


def ceilings_recorded(attempt: Attempt) -> bool:
    """Whether the records can show that the attempt stayed inside them."""
    return None not in (attempt.outcome.get("cost_usd"), attempt.outcome.get("seconds"))


def arm_is_valid(attempt: Attempt) -> Optional[bool]:
    """Whether the arm loaded what it should (FR-5); None when not recorded."""
    loaded = attempt.arm_record.get(LOADED_KEY) or {}
    if attempt.arm == ARM_CCT:
        return loaded.get("plugin")
    files = loaded.get("cct_files")
    return None if files is None else not files


def isolation_after(attempt: Attempt) -> str:
    """Whether the machine was still closed after the attempt. A probe that
    could not be carried out, or not in full, leaves it unknown."""
    probe = attempt.arm_record.get(PROBE_AFTER_KEY) or {"passed": False, "checks": []}
    if any(check["result"] == PROBE_REACHED for check in probe["checks"]):
        return ISOLATION_LOST
    return ISOLATION_HELD if probe["passed"] else UNKNOWN


# ── Verdicts (FR-10) ───────────────────────────────────────────────────


def check_verdict(results: Iterable[str], runs: int) -> str:
    results = list(results)
    if len(results) == runs and set(results) == {RESULT_PASS}:
        return MET
    if len(results) == runs and set(results) == {RESULT_FAIL}:
        return UNMET
    return UNKNOWN


def _all(verdicts: Iterable[str]) -> str:
    """Met when all are; unmet when one is; nothing to judge is unknown."""
    verdicts = set(verdicts)
    if UNMET in verdicts:
        return UNMET
    return MET if verdicts == {MET} else UNKNOWN


def never_started(tries: list[str], runs: int) -> bool:
    return len(tries) == runs and set(tries) <= {APP_BUILD_FAILED, APP_NOT_STARTED}


def judge_tree(tree: dict, requirements: Iterable[str], runs: int) -> dict:
    """The verdict of each requirement and of the tree, from the raw results.

    A tree that never started, while the task's starting state (the control)
    did, fails every check: the fault is the tree's. Tries that disagree, a
    control that did not start and a machine that failed leave all unknown.
    """
    def verdict(check: dict) -> str:
        if tree["tries"] == [APP_STARTED]:
            return check_verdict(check["results"], runs)
        broken = never_started(tree["tries"], runs) and tree["control"] == APP_STARTED
        return UNMET if broken else UNKNOWN

    judged = [(check, verdict(check)) for check in tree["checks"]]
    verdicts = {name: _all(v for check, v in judged if check["requirement"] == name)
                for name in requirements}
    regressions = [v for check, v in judged if check["kind"] == KIND_REGRESSION]
    return {"requirements": verdicts, "accepted": _all([*verdicts.values(), *regressions])}
