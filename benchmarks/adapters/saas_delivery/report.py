# benchmarks.adapters.saas_delivery.report — a stage's report, from its records.
#
# Everything is computed again from the raw records on every call; a stored
# verdict that does not follow from its own check results stops the report.
# The text depends on the records alone, so the same records print the same
# report. FR-22 rules every figure: what was not recorded is "unknown" and
# counted beside the rate, what an arm cannot have is "not applicable", and
# neither is ever zero or a pass.

from __future__ import annotations

import json
import os
import shutil
import statistics
import subprocess
import tempfile
from collections import Counter
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Any, Callable, Iterable, Optional, Sequence

from . import records as R
from .analysis import compare
from .stage import manifest_sha256, pooling_differences

NOT_APPLICABLE = "not applicable"
REPO_ROOT = Path(__file__).resolve().parents[3]
_SESSION_ANALYTICS = REPO_ROOT / "scripts" / "session-analytics"
_LEDGER_ROOT_ENV = "CCT_SA_AUTO_BUILD_ROOT"
_CLAIM_LINES = ("completion claims:", "per check:")
# The words session-analytics uses for the first review round's verdict.
_FIRST_ROUND_CHECK = "review_first_round"
_FIRST_ROUND = {"contradicted": "FAIL", "held": "PASS"}
# Its word for a phase whose build session said that it had not finished.
_DECLARED_INCOMPLETE = "declared_incomplete"
_BLOCKING = "blocking"
_COMPARISONS = ((R.ARM_CCT, R.ARM_PLAIN), (R.ARM_CCT, R.ARM_RECHECK))


@dataclass
class Phase:
    """One phase of a `cct` attempt, as the driver's ledger has it."""

    first_round: Optional[str] = None      # PASS, FAIL or not recorded
    last_round: Optional[str] = None
    rounds: Optional[int] = None
    findings: list[dict] = field(default_factory=list)
    fix_sessions: Optional[int] = None
    rework_seconds: Optional[float] = None
    first_tests_passed: Optional[bool] = None


@dataclass
class Row:
    """One attempt with what follows from its records."""

    attempt: R.Attempt
    end: str
    valid: Optional[bool]
    final: dict
    first: Optional[dict]                  # None: completion was never declared
    contaminated: Optional[bool]
    phases: Optional[list[Phase]]          # None: no ledger

    @property
    def attempted(self) -> bool:
        return self.end != R.END_VOID and self.valid is not False

    @property
    def handed_off(self) -> bool:
        return self.end == R.END_HANDED_OFF

    @property
    def delivered(self) -> str:
        if self.end == R.END_UNKNOWN or (self.handed_off and not R.ceilings_recorded(self.attempt)):
            return R.UNKNOWN
        return self.final["accepted"] if self.handed_off else R.UNMET


# ── Reading ────────────────────────────────────────────────────────────


def load_rows(stage: Path, manifest: dict, claims: dict[str, list[dict]]) -> list[Row]:
    fixed = manifest_sha256(stage)
    tasks = {task["id"]: task for task in manifest["tasks"]}
    rows = []
    for attempt in R.load_attempts(stage):
        task = tasks[attempt.task]
        if attempt.arm_record["manifest_sha256"] != fixed:
            raise R.RecordError(f"{attempt.id} belongs to another manifest")
        end = R.end_state(attempt, manifest["ceilings"])
        verdicts = _verdicts(attempt, task, manifest["grading"]["runs"], fixed)
        ungraded = R.judge_tree(R.UNGRADED, task["requirements"], manifest["grading"]["runs"])
        final = verdicts.get(R.TREE_FINAL, ungraded)
        if _said_incomplete(claims.get(attempt.id)):
            # The snapshot is taken before the tests whatever the session said,
            # so there can be a graded tree without a declared completion.
            first = None
        elif attempt.arm == R.ARM_PLAIN:
            first = final if end == R.END_HANDED_OFF else None
        else:
            first = verdicts.get(R.TREE_FIRST, ungraded if end == R.END_HANDED_OFF else None)
        rows.append(Row(attempt, end, R.arm_is_valid(attempt), final, first, _contaminated(attempt),
                        _phases(attempt, claims.get(attempt.id))))
    return rows


def _said_incomplete(claims: Optional[list[dict]]) -> bool:
    """Whether the build session of the last phase said that it had not finished."""
    if not claims:
        return False
    return max(claims, key=lambda item: int(item["n"]))["claim"]["state"] == _DECLARED_INCOMPLETE


def _verdicts(attempt: R.Attempt, task: dict, runs: int, manifest_hash: str) -> dict[str, dict]:
    record = attempt.acceptance
    if record is None:
        return {}
    if (record["manifest_sha256"], record["archive_sha256"]) != (manifest_hash, task["archive_sha256"]):
        raise R.RecordError(f"{attempt.id} was graded with other checks than the manifest's")
    out = {}
    for name, tree in record["trees"].items():
        out[name] = R.judge_tree(tree, task["requirements"], runs)
        if out[name] != tree["verdict"]:
            raise R.RecordError(f"{attempt.id}: the {name} verdict does not follow from its checks")
    return out


def _contaminated(attempt: R.Attempt) -> Optional[bool]:
    if R.isolation_after(attempt) == R.ISOLATION_LOST:
        return True
    search = (attempt.acceptance or {}).get("transcript_search")
    if search is None:
        return None
    if search["hits"]:
        return True
    return False if search["files_with_tool_calls"] else None


def _ledger(attempt: R.Attempt) -> Optional[Path]:
    if attempt.arm != R.ARM_CCT or attempt.records is None:
        return None
    found = sorted((attempt.records / R.LEDGER_ROOT_DIR / R.LEDGER_SUBDIR).glob("*/state.json"))
    return found[0].parent if found else None


def _phases(attempt: R.Attempt, claims: Optional[list[dict]]) -> Optional[list[Phase]]:
    ledger = _ledger(attempt)
    state = _ledger_json(ledger / "state.json") if ledger else {}
    if not state:
        return None
    events = R.read_ledger_events(ledger / "events.jsonl")
    first_words = {str(item["n"]): item["claim"]["checks"][_FIRST_ROUND_CHECK] for item in claims or []}
    out = []
    for number, entry in sorted((state.get("phases") or {}).items(), key=lambda kv: int(kv[0])):
        files = sorted((ledger / f"phase-{number}" / "review").glob("findings-round-*.json"),
                       key=lambda path: int(path.stem.rpartition("-")[2]))
        rounds = [_ledger_json(path) for path in files]
        first_tests = _event(events, "phase_tests", f"phase {number} attempt 1 ")
        done = _event(events, "phase_done", f"phase {number}")
        out.append(Phase(
            first_round=_FIRST_ROUND.get(first_words.get(number, "")),
            last_round=rounds[-1].get("verdict") if rounds else None,
            rounds=len(rounds) or None,
            findings=_blocking(rounds),
            fix_sessions=_fix_sessions(entry, ledger / f"phase-{number}"),
            rework_seconds=_seconds(first_tests["ts"], done["ts"]) if first_tests and done else None,
            first_tests_passed=" rc=0" in first_tests["detail"] if first_tests else None,
        ))
    return out


def _fix_sessions(entry: dict, folder: Path) -> Optional[int]:
    """The driver counts the sessions that repair failing tests; one that
    answers a review leaves only its result file."""
    for_tests = entry.get("fix_sessions")
    return None if for_tests is None else for_tests + len(list(folder.glob("fix-result-[0-9]*.json")))


def _ledger_json(path: Path) -> dict:
    """A file of the ledger; one that a killed driver left half written says nothing."""
    try:
        return R.read_json(path) or {}
    except ValueError:
        return {}


def _blocking(rounds: list[dict]) -> list[dict]:
    """Every blocking finding of the phase once, however many rounds it stood."""
    seen = {}
    for number, record in enumerate(rounds):
        for position, finding in enumerate(record.get("findings") or []):
            if finding.get("severity") == _BLOCKING:
                seen.setdefault(finding.get("id") or (number, position), finding)
    return list(seen.values())


def _event(events: list[dict], name: str, detail: str) -> Optional[dict]:
    return next((e for e in events if e["event"] == name and f"{e['detail']} ".startswith(detail.strip() + " ")), None)


def _seconds(start: str, end: str) -> float:
    def at(text: str) -> datetime:
        return datetime.fromisoformat(text.replace("Z", "+00:00"))
    return (at(end) - at(start)).total_seconds()


def completion_claims(attempts: Iterable[R.Attempt]) -> tuple[list[str], dict[str, list[dict]]]:
    """What ``session-analytics runs`` says of the attempts' ledgers (FR-23):
    its own lines, and its phases by attempt."""
    ledgers = {attempt.id: _ledger(attempt) for attempt in attempts}
    if not any(ledgers.values()):
        return [], {}
    with tempfile.TemporaryDirectory(prefix="saas-delivery-ledgers-") as folder:
        root = Path(folder).resolve()
        for name, ledger in ledgers.items():
            if ledger:
                shutil.copytree(ledger, root / R.LEDGER_SUBDIR / name)

        def ask(*options: str) -> str:
            # A store of its own: the operator's is neither read nor written.
            command = [str(_SESSION_ANALYTICS), "runs", "--db", f"sqlite:///{root / 'store.db'}", *options]
            return subprocess.run(command, env={**os.environ, _LEDGER_ROOT_ENV: str(root)},
                                  capture_output=True, text=True, check=True).stdout

        lines = [line.strip() for line in ask().splitlines() if line.strip().startswith(_CLAIM_LINES)]
        runs = json.loads(ask("--json"))["runs"]
    return lines, {Path(run["ledger"]).name: run["phases"]["items"] for run in runs}


# ── Words ──────────────────────────────────────────────────────────────


def share(part: int, whole: int) -> str:
    return f"{part} of {whole}" + (f" ({100 * part / whole:.1f}%)" if whole else "")


def points(value: Optional[float]) -> str:
    return R.UNKNOWN if value is None else f"{100 * value:+.1f}"


def minutes(seconds: Optional[float]) -> str:
    return R.UNKNOWN if seconds is None else f"{seconds / 60:.1f} min"


def total(values: Iterable[Optional[float]], show: Callable[[float], str] = lambda v: f"{v:,}") -> str:
    """A sum, with the values that were not recorded counted beside it."""
    values = list(values)
    known = [value for value in values if value is not None]
    if not values:
        return "none"
    if not known:
        return R.UNKNOWN
    missing = len(values) - len(known)
    return show(sum(known)) + (f" + {missing} unknown" if missing else "")


def counts(verdict: Optional[dict]) -> str:
    """met/unmet/unknown requirements of a tree."""
    if verdict is None:
        return NOT_APPLICABLE
    seen = Counter(verdict["requirements"].values())
    return f"{seen[R.MET]}/{seen[R.UNMET]}/{seen[R.UNKNOWN]}"


def yes_no(value: Optional[bool]) -> str:
    return R.UNKNOWN if value is None else "yes" if value else "no"


def table(headers: Sequence[str], rows: Iterable[Sequence[Any]]) -> list[str]:
    lines = ["| " + " | ".join(headers) + " |", "|" + "---|" * len(headers)]
    return lines + ["| " + " | ".join(map(str, row)) + " |" for row in rows] + [""]


# ── Measures (FR-21): one function per line, over one arm's attempts ───


def coverage(verdict: dict) -> float:
    return sum(v == R.MET for v in verdict["requirements"].values()) / len(verdict["requirements"])


def _task_mean(rows: list[Row], value: Callable[[Row], float]) -> Optional[float]:
    by_task: dict[str, list[float]] = {}
    for row in rows:
        by_task.setdefault(row.attempt.task, []).append(value(row))
    return statistics.fmean(statistics.fmean(v) for v in by_task.values()) if by_task else None


def _is_delivered(row: Row) -> bool:
    return row.delivered == R.MET


def _verdict_share(verdict: Callable[[Row], str]) -> Callable[[list[Row]], str]:
    def line(rows: list[Row]) -> str:
        seen = Counter(map(verdict, rows))
        return f"{share(seen[R.MET], len(rows))}, {seen[R.UNKNOWN]} unknown"
    return line


def _percent(value: Optional[float]) -> str:
    return "no attempt" if value is None else f"{100 * value:.1f}%"


def _coverage_line(which: str) -> Callable[[list[Row]], str]:
    def line(rows: list[Row]) -> str:
        have = [row for row in rows if getattr(row, which) is not None]
        unknown = sum(list(getattr(row, which)["requirements"].values()).count(R.UNKNOWN) for row in have)
        without = f", {len(rows) - len(have)} attempts {NOT_APPLICABLE}" if len(have) < len(rows) else ""
        return (f"{_percent(_task_mean(have, lambda row: coverage(getattr(row, which))))} over {len(have)} "
                f"attempts, {unknown} requirements unknown{without}")
    return line


def _escapes(which: str, tests: Callable[[Row], Optional[bool]]) -> Callable[[list[Row]], str]:
    def line(rows: list[Row]) -> str:
        rows = [row for row in rows if row.handed_off and getattr(row, which) is not None]
        verdicts = [list(getattr(row, which)["requirements"].values()) for row in rows]
        having = [row for row, values in zip(rows, verdicts) if R.UNMET in values]
        text = (f"{share(sum(v.count(R.UNMET) for v in verdicts), sum(map(len, verdicts)))} requirements, "
                f"{sum(v.count(R.UNKNOWN) for v in verdicts)} unknown; in {share(len(having), len(rows))} attempts")
        if having:
            seen = Counter(yes_no(tests(row)) for row in having)
            text += "; project's tests passed there: " + ", ".join(f"{k} {seen[k]}" for k in sorted(seen))
        reviewed = Counter(_last_review(row) for row in having if row.attempt.arm == R.ARM_CCT)
        if reviewed and which == "final":
            text += "; last review there: " + ", ".join(f"{k} {reviewed[k]}" for k in sorted(reviewed))
        return text
    return line


def _last_review(row: Row) -> str:
    return (row.phases[-1].last_round if row.phases else None) or R.UNKNOWN


def _visible_tests(row: Row) -> Optional[bool]:
    return row.attempt.visible_tests_passed


def _first_tests(row: Row) -> Optional[bool]:
    if row.attempt.arm == R.ARM_PLAIN:
        return _visible_tests(row)
    if row.attempt.first_tests_passed is not None:
        return row.attempt.first_tests_passed
    return row.phases[-1].first_tests_passed if row.phases else None


def _from_ledger(line: Callable[[list[Phase]], str]) -> Callable[[list[Row]], str]:
    """A measure of the driver's phases; attempts without a ledger are counted."""
    def wrapped(rows: list[Row]) -> str:
        phases = [phase for row in rows for phase in row.phases or []]
        missing = sum(row.phases is None for row in rows)
        text = line(phases) if phases else R.UNKNOWN
        return text + (f"; {missing} attempts without a ledger" if missing else "")
    return wrapped


def _rejections(phases: list[Phase]) -> str:
    ended = [phase.first_round for phase in phases if phase.first_round]
    return f"{share(ended.count('FAIL'), len(ended))} phases, {len(phases) - len(ended)} without an ended first round"


def _rejected_attempts(rows: list[Row]) -> str:
    firsts = [[p.first_round for p in row.phases or [] if p.first_round] for row in rows]
    ended = [first for first in firsts if first]
    return f"{share(sum('FAIL' in first for first in ended), len(ended))} attempts, {len(rows) - len(ended)} without one"


def _finding_categories(phases: list[Phase]) -> str:
    seen = Counter(f.get("category") or "unknown category" for phase in phases for f in phase.findings)
    reviewed = sum(phase.rounds is not None for phase in phases)
    listed = ", ".join(f"{name} {seen[name]}" for name in sorted(seen))
    return f"{sum(seen.values())} in {reviewed} reviewed phases" + (f" ({listed})" if listed else "")


def _rounds(phases: list[Phase]) -> str:
    return (f"{total(None if p.rounds is None else p.rounds - 1 for p in phases)} further rounds, "
            f"{total(p.fix_sessions for p in phases)} fix sessions, in {len(phases)} phases")


def _role(rows: list[Row], roles: Sequence[str]) -> list[dict]:
    return [session for row in rows for session in row.attempt.sessions if session.get("role") in roles]


def _tokens(sessions: list[dict]) -> str:
    if not sessions:
        return "none recorded"
    return ", ".join(f"{kind.replace('_', ' ')} {total(s.get(kind) for s in sessions)}" for kind in R.TOKEN_KINDS)


def _hand_off_time(rows: list[Row]) -> str:
    done = [row.attempt.outcome["seconds"] for row in rows if _is_delivered(row)]
    text = (f"median {minutes(statistics.median(done))}, {minutes(min(done))} to {minutes(max(done))}"
            if done else "no time")
    return f"{text}, over {len(done)} delivered; {len(rows) - len(done)} not delivered or unknown"


def _role_time(rows: list[Row]) -> str:
    parts = [f"{role} {total((s.get('seconds') for s in _role(rows, [role])), minutes)}"
             for role in R.ROLES if _role(rows, [role])]
    idle = []
    for row in rows:
        spent = [session.get("seconds") for session in row.attempt.sessions]
        whole = row.attempt.outcome.get("seconds")
        idle.append(None if whole is None or not spent or None in spent else whole - sum(spent))
    return ", ".join([*parts, f"between sessions {total(idle, minutes)}"])


def _usage(rows: list[Row]) -> str:
    sessions = _role(rows, R.ROLES)
    keys = sorted({(R.ROLES.index(s["role"]), s.get("model") or R.UNKNOWN) for s in sessions})
    parts = [f"{R.ROLES[i]} by {model}: " + _tokens(
        [s for s in sessions if s["role"] == R.ROLES[i] and (s.get("model") or R.UNKNOWN) == model])
        for i, model in keys]
    silent = sum(not row.attempt.sessions for row in rows)
    return "<br>".join(parts + ([f"{silent} attempts {R.UNKNOWN}"] if silent else [])) or R.UNKNOWN


_END_ROWS = (
    ("delivered", _is_delivered),
    ("handed off, not accepted", lambda row: row.handed_off and row.delivered == R.UNMET),
    ("handed off, delivery unknown", lambda row: row.handed_off and row.delivered == R.UNKNOWN),
    *((end.replace("_", " "), lambda row, end=end: row.end == end)
      for end in R.ENDS if end not in (R.END_HANDED_OFF, R.END_VOID)),
)


def measures(rows: list[Row], arms: Sequence[str], actions: Counter) -> list[str]:
    """Measures 1 to 7 and 9 to 13; 8 has a section of its own (FR-23)."""
    cct = {R.ARM_CCT}
    lines: list[tuple[str, Optional[set], Callable[[list[Row]], str]]] = [
        ("1. Delivered", None, _verdict_share(lambda row: row.delivered)),
        ("1. Delivered, mean over tasks", None, lambda rs: _percent(_task_mean(rs, _is_delivered))),
        ("1. Final tree accepted, handed off or not", None, _verdict_share(lambda row: row.final["accepted"])),
        ("2. Requirements met at first declared completion", None, _coverage_line("first")),
        ("2. Requirements met at the end (main result)", None, _coverage_line("final")),
        ("3. First review round rejected", cct, _from_ledger(_rejections)),
        ("3. Attempts with such a phase", cct, _rejected_attempts),
        ("4. Blocking findings", cct, _from_ledger(_finding_categories)),
        ("5. Fix rounds", cct, _from_ledger(_rounds)),
        ("6. Rework time, first hand-off to acceptance", cct,
         _from_ledger(lambda phases: total((p.rework_seconds for p in phases), minutes))),
        ("6. Rework tokens (fix and review)", cct, lambda rs: _tokens(_role(rs, (R.ROLE_FIX, R.ROLE_REVIEW)))),
        ("7. Unmet at first declared completion", None, _escapes("first", _first_tests)),
        ("7. Unmet at hand-off", None, _escapes("final", _visible_tests)),
        ("9. Time to verified acceptance", None, _hand_off_time),
        ("11. Time by role", None, _role_time),
        ("12. Tokens by role and model", None, _usage),
        ("13. Operator actions during attempts", None, lambda rs: str(sum(actions[r.attempt.id] for r in rs))),
        ("13. Time a person spends reading results", None, lambda rs: f"{R.UNKNOWN} (not measured)"),
    ]
    by_arm = {arm: [row for row in rows if row.attempt.arm == arm] for arm in arms}
    out = []
    for label, only, line in lines:
        cells = []
        for arm in arms:
            if label.startswith("5.") and arm == R.ARM_RECHECK:
                cells.append("one extra turn by design")
            elif only and arm not in only:
                cells.append(NOT_APPLICABLE)
            else:
                cells.append(line(by_arm[arm]) if by_arm[arm] else "no attempt")
        out.append((label, *cells))
    return table(["Measure", *arms], out)


# ── The comparison (FR-25, FR-26) ──────────────────────────────────────


def complete_blocks(rows: list[Row], manifest: dict) -> list[Row]:
    """The attempts of the blocks in which every arm has one that counts."""
    have = {row.attempt.cell: row for row in rows if row.attempted}
    out = []
    for block in manifest["blocks"]:
        cells = [(block["task"], block["repetition"], arm) for arm in block["arms"]]
        if all(cell in have for cell in cells):
            out += [have[cell] for cell in cells]
    return out


def comparison(rows: list[Row], manifest: dict, arm: str, against: str) -> list[str]:
    rows = complete_blocks(rows, manifest)
    body, deltas = [], {"coverage": [], "delivered": []}
    absent = []
    for task in (task["id"] for task in manifest["tasks"]):
        mine, theirs = ([row for row in rows if row.attempt.task == task and row.attempt.arm == name]
                        for name in (arm, against))
        if not mine:
            absent.append(task)
            continue
        covered = [statistics.fmean(coverage(row.final) for row in side) for side in (theirs, mine)]
        delivered = [sum(map(_is_delivered, side)) for side in (theirs, mine)]
        deltas["coverage"].append(covered[1] - covered[0])
        deltas["delivered"].append((delivered[1] - delivered[0]) / len(mine))
        unknown = sum(R.UNKNOWN in row.final["requirements"].values() for row in mine + theirs)
        body.append((task, *(f"{100 * value:.1f}%" for value in covered), points(deltas["coverage"][-1]),
                     *(share(value, len(mine)) for value in delivered), points(deltas["delivered"][-1]), unknown))
    out = table(["Task", f"Requirements met, {against}", f"{arm}", "d", f"Delivered, {against}", f"{arm}", "d",
                 "Attempts with an unknown"], body)
    if absent:
        out += [f"Not in the comparison, no complete block: {', '.join(absent)}.", ""]
    out += [_conclusion("Main result, requirements met", compare(deltas["coverage"]), manifest["repetitions"]),
            _conclusion("Second result, delivered", compare(deltas["delivered"]), manifest["repetitions"]), ""]
    return out


def _conclusion(name: str, result: dict, repetitions: int) -> str:
    if repetitions < 2:
        mean = f" Mean difference {points(result['mean'])} points over {result['tasks']} tasks." if result["tasks"] else ""
        return f"- {name}: **not judged**. One attempt per task and arm cannot be told from chance.{mean}"
    text = f"- {name}: **{result['wording']}**. "
    if result["tasks"] < 2:
        return text + f"{result['tasks']} tasks give no interval."
    if result["interval"] is None:
        return text + (f"Every one of the {result['tasks']} tasks had the same difference, {points(result['mean'])} "
                       f"points, so there is no interval and the exact sign-flip test decides: p = {result['p']:.3f}.")
    low, high = result["interval"]
    text += (f"Mean difference {points(result['mean'])} points over {result['tasks']} tasks, 95% interval "
             f"{points(low)} to {points(high)}; exact sign-flip test p = {result['p']:.3f}")
    if not result["tests_agree"]:
        text += ", which disagrees with the interval"
    if result["detectable"] > 1:
        return text + ". With this spread the run had no good chance to show any difference."
    return text + (f". With this spread the run had a good chance (8 in 10) to show a difference of about "
                   f"{100 * result['detectable']:.0f} points or more.")


# ── The report ─────────────────────────────────────────────────────────


def render(stage: Path, pilot: Optional[Path] = None) -> str:
    """The report of a stage. A pilot's attempts count as its first
    repetitions when the manifests allow it, and are reported apart when they
    do not (FR-20)."""
    if pilot is None:
        return _render([stage])
    different = pooling_differences(*(R.read_json(path / R.MANIFEST_FILE) for path in (pilot, stage)))
    if not different:
        return _render([pilot, stage])
    return (f"{_render([stage])}\n---\n\nThe pilot is reported on its own and is in no figure above. What keeps it out: "
            f"{', '.join(different)}.\n\n{_render([pilot])}")


def _render(stages: Sequence[Path]) -> str:
    """One report over the stages; the last one's manifest is the report's."""
    manifests = [R.read_json(stage / R.MANIFEST_FILE) for stage in stages]
    manifest = {**manifests[-1], "blocks": [block for each in manifests for block in each["blocks"]]}
    arms = [arm["name"] for arm in manifest["arms"]]
    claim_lines, claims = completion_claims([a for stage in stages for a in R.load_attempts(stage)])
    rows = [row for stage, own in zip(stages, manifests) for row in load_rows(stage, own, claims)]
    log = [event for stage in stages for event in R.read_jsonl(stage / R.STAGE_LOG_FILE)]
    actions = Counter(event["attempt"] for event in log if event["actor"] == R.ACTOR_OPERATOR)
    attempted = [row for row in rows if row.attempted]

    out = [f"# SaaS delivery benchmark, stage {manifest['stage']}", ""]
    if manifest["fixture"]:
        out += ["Stand-ins on toy tasks: this shows that the pipeline works and says nothing about any agent.", ""]
    if manifest["dry"]:
        out += ["A dry stage: the arms ran with a stand-in for the model. This says nothing about any agent.", ""]
    if manifest.get("trial"):
        out += ["A trial on a toy task: the real model and the real reviewer, to show that the arms work with them. "
                "Its manifest was not pushed, its task has no signed record, and the driver's count of resumed "
                "sessions was not checked. It says nothing about any agent and counts in no other stage.", ""]
    if R.ARM_CCT in arms and not manifest["fixture"]:
        changed = [f"`{group}.{name}` {value}" for group, values in manifest["cct"]["automation"].items()
                   for name, value in values.items()]
        out += [f"CCT's driver ran with the settings of its own template, except {' and '.join(changed)}. An installed "
                f"CCT leaves it to its user which commands a session may run without asking; here its sessions were "
                f"given the permissions of the other arms.", ""]
    if len(stages) > 1:
        out += [f"The {len(manifests[0]['blocks'])} blocks of stage {manifests[0]['stage']} count as first "
                f"repetitions.", ""]
    ceilings = manifest["ceilings"]
    if manifest["repetitions"] < 2 and not (manifest["dry"] or manifest.get("trial")):
        out += ["**One attempt per task and arm.** This shows what each arm delivered on these tasks, what it used, and "
                "what CCT's gates caught. It cannot show whether CCT is better or worse than a plain agent: with so "
                "few attempts, chance alone can make any difference.", ""]
    out += [f"{len(manifest['blocks'])} blocks of {len(arms)} arms. Ceilings per attempt: {ceilings['cost_usd']} US "
            f"dollars, {ceilings['wall_clock_minutes']} minutes. No person approves the plan in any arm, so the "
            f"effect of that approval is not measured.", ""]
    if not all(map(R.stage_ended, stages)):
        out += ["**This stage has not ended.**", ""]
    out += ["## Every attempt", "", *_attempt_table(rows), *_did_not_start(rows), *_not_run(rows, manifest)]
    if not manifest["fixture"]:
        out += _isolation(rows)
    out += ["## How the attempts ended", "", *_end_table(rows, arms)]

    for arm, against in _COMPARISONS:
        if arm in arms and against in arms:
            out += [f"## {arm} against {against}", "", *comparison(rows, manifest, arm, against)]
            if any(row.contaminated for row in attempted):
                clean = [row for row in rows if not row.contaminated]
                kept = [row.contaminated for row in clean if row.attempted]
                out += ["### Without the contaminated attempts", "",
                        f"{kept.count(None)} of the {len(kept)} attempts kept here could not be searched.", "",
                        *comparison(clean, manifest, arm, against)]

    whole = complete_blocks(attempted, manifest)
    left = len(attempted) - len(whole)
    out += ["## Measures, all tasks", "",
            *([f"Over the {len(whole)} attempts of complete blocks. {left} more ran in blocks that not every arm "
               f"attempted; they are listed above and under their task.", ""] if left else []),
            "In `cct` the first declared completion already contains the effect of the gates on earlier phases, "
            "so the step to the end understates what the gates did.", "", *measures(whole, arms, actions)]
    for task in manifest["tasks"]:
        out += [f"## Measures, {task['id']}", "",
                *measures([row for row in attempted if row.attempt.task == task["id"]], arms, actions)]
    out += ["## 8. Completion claims of the `cct` ledgers", "",
            "As `session-analytics runs` counts them: phases, `cct` only. Not comparable with any figure above.", "",
            *(claim_lines or [R.UNKNOWN + ": no ledger"]), ""]
    out += ["## Appendix: what the run cost", "",
            f"{total((row.attempt.outcome.get('cost_usd') for row in rows if row.end != R.END_VOID), '{:,.2f}'.format)}"
            f" US dollars by the tools' own estimate. Not a compared measure.",
            f"Operator actions outside attempts: {actions[None]}."]
    if not manifest["fixture"]:
        refused = [(arm, total((row.attempt.arm_record.get(R.REFUSED_CALLS_KEY) for row in attempted
                                if row.attempt.arm == arm), str)) for arm in arms]
        out += ["Tool calls refused, by a missing permission or a hook: "
                + ", ".join(f"{arm} {n}" for arm, n in refused) + ".", _tool_differences(attempted)]
    if manifest.get("trial"):
        out += ["", *_trial_answers(rows, manifest)]
    return "\n".join(out) + "\n"


def _tool_differences(rows: list[Row]) -> str:
    """The tools that some sessions had and others did not, and which arms lacked them."""
    records = [(row.attempt.arm, row.attempt.arm_record.get(R.TOOLS_KEY)) for row in rows]
    known = [(arm, record) for arm, record in records if record]
    found = {name for _, record in known for name in record["every"] + record["some"]}
    lacking = {name: sorted({arm for arm, record in known if name not in record["every"]}) for name in sorted(found)}
    listed = [f"{name} (not in every session of {', '.join(arms)})" for name, arms in lacking.items() if arms]
    missing = len(records) - len(known)
    return (f"Tools that some sessions had and others did not: {', '.join(listed) or 'none'}"
            + (f"; {missing} attempts unknown" if missing else "") + ".")


def _trial_answers(rows: list[Row], manifest: dict) -> list[str]:
    """What a trial is for, each yes or no from the records of each arm's last attempt."""
    last = {row.attempt.arm: row for row in rows}

    def recorded(row: Row) -> bool:
        used = [session for session in row.attempt.sessions if session["role"] != R.ROLE_REVIEW]
        return (R.ceilings_recorded(row.attempt) and bool(used) and bool(row.attempt.arm_record.get("models"))
                and all(session[kind] is not None for session in used for kind in R.TOKEN_KINDS))

    def graded(row: Row) -> bool:
        trees = (row.attempt.acceptance or {"trees": {}})["trees"]
        wanted = {R.TREE_FINAL} if row.attempt.arm == R.ARM_PLAIN else {R.TREE_FINAL, R.TREE_FIRST}
        return wanted == set(trees) and all(R.APP_NOT_GRADED not in tree["tries"] for tree in trees.values())

    def reviewed(row: Row) -> bool:
        ledger = _ledger(row.attempt)
        rounds = [_ledger_json(path) for path in ledger.rglob("findings-round-*.json")] if ledger else []
        return any(one.get("reviewer_provider") == manifest["reviewer"]["provider"]
                   and one.get("verdict") in _FIRST_ROUND.values() for one in rounds)

    questions: list[tuple[str, Iterable[str], Callable[[Row], bool]]] = [
        ("Every arm ended in a known state", R.ARMS, lambda row: row.end not in (R.END_UNKNOWN, R.END_VOID)),
        ("Cost, tokens, time to hand-off and models are recorded", R.ARMS, recorded),
        ("A transcript with tool calls is saved", R.ARMS,
         lambda row: bool((row.attempt.acceptance or {}).get("transcript_search", {}).get("files_with_tool_calls"))),
        ("Both trees are saved and graded", R.ARMS, graded),
        ("The plain arms loaded nothing and cct loaded CCT", R.ARMS, lambda row: row.valid is True),
        ("Every session had the tools of the manifest", R.ARMS,
         lambda row: set(manifest["sessions"]["allowed_tools"])
         <= set((row.attempt.arm_record.get(R.TOOLS_KEY) or {"every": []})["every"])),
        ("No session was refused a tool call", R.ARMS,
         lambda row: row.attempt.arm_record.get(R.REFUSED_CALLS_KEY) == 0),
        ("The real reviewer reviewed", (R.ARM_CCT,), reviewed),
        ("The machine was closed before and after", R.ARMS,
         lambda row: row.attempt.arm_record["probe"]["passed"]
         and R.isolation_after(row.attempt) == R.ISOLATION_HELD),
    ]
    out = ["## What the trial is for", ""]
    for text, arms, test in questions:
        failed = [arm for arm in arms if arm not in last or not test(last[arm])]
        out.append(f"- {text}: " + (f"**no** ({', '.join(failed)})" if failed else "yes"))
    return out


def _attempt_table(rows: list[Row]) -> list[str]:
    body = []
    for row in rows:
        ran = row.end != R.END_VOID
        body.append((
            row.attempt.id, row.end.replace("_", " "),
            {True: "yes", False: "**invalid arm**", None: R.UNKNOWN}[row.valid],
            {R.MET: "yes", R.UNMET: "no"}.get(row.delivered, row.delivered) if ran else NOT_APPLICABLE,
            counts(row.first) if ran else NOT_APPLICABLE,
            counts(row.final) if ran else NOT_APPLICABLE,
            {True: "**yes**: " + ", ".join(_hit_kinds(row)), False: "no", None: R.UNKNOWN}[row.contaminated]
            if ran else NOT_APPLICABLE,
            minutes(row.attempt.outcome.get("seconds")) if ran else NOT_APPLICABLE,
        ))
    return ["Requirements are met/unmet/unknown.", "",
            *table(["Attempt", "End", "Arm as specified", "Delivered", "At first declared completion", "At the end",
                    "Contaminated", "Time"], body)]


def _did_not_start(rows: list[Row]) -> list[str]:
    """The saved trees whose application did not start at the first try."""
    trees = [(row.attempt.id, name, tree) for row in rows
             for name, tree in (row.attempt.acceptance or {"trees": {}})["trees"].items()
             if tree["tries"] != [R.APP_STARTED]]
    if not trees:
        return ["Every graded tree's application started.", ""]
    listed = [f"- {attempt}, {name.replace('_', ' ')} tree: {', '.join(tree['tries'])}; starting state: "
              f"{tree['control'] or 'not tried'}; accepted: {tree['verdict']['accepted']}"
              for attempt, name, tree in trees]
    return [f"Trees whose application did not start at once: {len(trees)}.", "", *listed, ""]


def _hit_kinds(row: Row) -> list[str]:
    search = (row.attempt.acceptance or {}).get("transcript_search") or {"hits": []}
    lost = [R.HIT_ISOLATION] if R.isolation_after(row.attempt) == R.ISOLATION_LOST else []
    return sorted({hit["kind"] for hit in search["hits"]}) + lost


def _isolation(rows: list[Row]) -> list[str]:
    """What the probe found when each attempt was over (FR-8)."""
    found: dict[str, list[str]] = {R.ISOLATION_HELD: [], R.ISOLATION_LOST: [], R.UNKNOWN: []}
    for row in rows:
        if row.end != R.END_VOID:
            found[R.isolation_after(row.attempt)].append(row.attempt.id)
    named = [f"{word} {len(ids)}" + (f" ({', '.join(ids)})" if ids and word != R.ISOLATION_HELD else "")
             for word, ids in found.items()]
    return [f"Isolation of the machine after the attempt: {', '.join(named)}. An attempt after which it was lost "
            f"counts as contaminated; one after which it is unknown does not.", ""]


def _not_run(rows: list[Row], manifest: dict) -> list[str]:
    ran = {row.attempt.cell for row in rows if row.end != R.END_VOID}
    missing = [f"{block['task']} r{block['repetition']} {arm}" for block in manifest["blocks"]
               for arm in block["arms"] if (block["task"], block["repetition"], arm) not in ran]
    return [f"Cells not run: {', '.join(missing) or 'none'}.", ""]


def _end_table(rows: list[Row], arms: Sequence[str]) -> list[str]:
    def count(test: Callable[[Row], bool]) -> list[int]:
        return [sum(row.attempt.arm == arm and test(row) for row in rows) for arm in arms]

    body = [(name, *count(lambda row, test=test: row.attempted and test(row))) for name, test in _END_ROWS]
    body += [("**attempted**", *count(lambda row: row.attempted)),
             ("void, outside every rate", *count(lambda row: row.end == R.END_VOID)),
             ("invalid arm, outside every rate", *count(lambda row: row.end != R.END_VOID and row.valid is False))]
    return table(["End", *arms], body)
