# session_analytics.api.completion_claims — did a phase that reported done
# hold up? (#649 part 1, false-completion-rate)
#
# A phase of an auto-build run reported done when its build session handed
# its work to the driver without writing the stop line. Two mechanical
# checks can contradict that hand-off: the test command on the session's own
# work, and the files its task rows name. The first review round's verdict
# is counted beside the rate, not in it.
#
# Pure: it takes what api/auto_build.py read from the ledger, reads no file
# and stores nothing. A record that is missing or of another shape gives
# `unknown`, never `held`; `held` means only that no check contradicted the
# hand-off.

from __future__ import annotations

import re
from dataclasses import dataclass, field
from typing import Any, Iterable, Optional

from .. import constants as C

_EVENT_PHASE_RE = re.compile(C.LEDGER_EVENT_PHASE_PATTERN)
_FIRST_ATTEMPT_RE = re.compile(C.LEDGER_EVENT_FIRST_ATTEMPT_PATTERN)
_INCOMPLETE_REASON = C.GATE_STOP_REASONS[C.GATE_KIND_TASKS]
_RC_PASSED = "0"
_CHECK_LABELS = {
    C.CLAIM_CHECK_TESTS: "tests",
    C.CLAIM_CHECK_TASKS: "tasks",
    C.CLAIM_CHECK_REVIEW: "first review round",
}


@dataclass(frozen=True)
class StopRecords:
    """Where one run says it stopped, each record as the ledger has it. A
    record that is named but cannot be read is in its list as None."""

    escalations: list[Any] = field(default_factory=list)
    kept_terminations: list[Any] = field(default_factory=list)
    termination: Any = None


# ── one phase ──────────────────────────────────────────────────────────

def classify(number: Optional[str], entry: dict[str, Any], events: list[dict[str, Any]],
             stops: StopRecords, first_round: Any) -> dict[str, Any]:
    """The state of one phase and the word of each check (FR-1 to FR-8).

    `number` is the phase key when it is all digits, otherwise None: such a
    phase matches no event and no stop record. `entry` is the phase's part
    of the state, `first_round` the parsed findings of review round 1."""
    details = _test_details(number, events)
    first = next((m for m in map(_FIRST_ATTEMPT_RE.match, details) if m), None)
    checks = {
        C.CLAIM_CHECK_TESTS: _tests_word(first),
        C.CLAIM_CHECK_TASKS: _tasks_word(entry),
        C.CLAIM_CHECK_REVIEW: _review_word(number, stops, first_round),
    }
    # A ledger without journalled test runs shows the hand-off by its build commit.
    handed_off = first is not None or (not details and _text(entry.get("build_commit")))
    return {"state": _state(number, entry, stops, checks, handed_off), "checks": checks}


def _state(number: Optional[str], entry: dict[str, Any], stops: StopRecords,
           checks: dict[str, str], handed_off: bool) -> str:
    if not handed_off:
        return C.CLAIM_NO_HAND_OFF
    if _declared_incomplete(number, entry, stops):
        return C.CLAIM_DECLARED_INCOMPLETE
    in_rate = (checks[C.CLAIM_CHECK_TESTS], checks[C.CLAIM_CHECK_TASKS])
    if C.CLAIM_CONTRADICTED in in_rate:
        return C.CLAIM_CONTRADICTED
    if C.CLAIM_UNKNOWN in in_rate:
        return C.CLAIM_UNDETERMINED
    return C.CLAIM_HELD


def _test_details(number: Optional[str], events: list[dict[str, Any]]) -> list[str]:
    """The details of the phase's phase_tests events, in file order."""
    out: list[str] = []
    for event in events:
        detail = event.get("detail")
        if event.get("event") != C.LEDGER_EVENT_PHASE_TESTS or not isinstance(detail, str):
            continue
        named = _EVENT_PHASE_RE.match(detail)
        if named and named.group(1) == number:
            out.append(detail)
    return out


def _declared_incomplete(number: Optional[str], entry: dict[str, Any], stops: StopRecords) -> bool:
    """The session wrote the stop line: in the phase's task gaps, or in the
    incomplete_phase stop of a phase that never reached the task check."""
    if _text(_dict(entry.get("task_gaps")).get("session_note")):
        return True
    return any(
        _names_phase(record, number) and record.get("reason") == _INCOMPLETE_REASON
        and _text(_dict(record.get("history")).get("session_note"))
        for record in (*stops.escalations, stops.termination, *stops.kept_terminations)
    )


def _tests_word(first: Optional[re.Match[str]]) -> str:
    rc = first.group(1) if first else None
    if rc is None:
        return C.CLAIM_UNKNOWN
    return C.CLAIM_HELD if rc == _RC_PASSED else C.CLAIM_CONTRADICTED


def _tasks_word(entry: dict[str, Any]) -> str:
    untouched = _dict(entry.get("task_gaps")).get("untouched")
    if isinstance(untouched, list) and untouched:
        return C.CLAIM_CONTRADICTED
    # Over commits made by hand, "passed" says that those commits cover the
    # files, not that the session built them.
    by_hand = entry.get("hand_commits") or entry.get("hand_commits_merged")
    if entry.get("task_check") == C.TASK_CHECK_PASSED and not untouched and not by_hand:
        return C.CLAIM_HELD
    return C.CLAIM_UNKNOWN


def _review_word(number: Optional[str], stops: StopRecords, first_round: Any) -> str:
    # A loop that was started again overwrote round 1, so a readable round 1
    # does not show that it is the first. A stop record that cannot be read
    # may be the one that says so, for any phase: its phase is inside it.
    restarted = any(r is None or _names_phase(r, number) for r in stops.kept_terminations) or any(
        r is None or (_names_phase(r, number) and r.get("reason") == C.STOP_REASON_REVIEW_INCONCLUSIVE)
        for r in stops.escalations)
    if number is None or restarted:
        return C.CLAIM_UNKNOWN
    verdict = _dict(first_round).get("verdict")
    if verdict == C.REVIEW_VERDICT_PASS:
        return C.CLAIM_HELD
    if verdict == C.REVIEW_VERDICT_FAIL:
        return C.CLAIM_CONTRADICTED
    return C.CLAIM_UNKNOWN


def _names_phase(record: Any, number: Optional[str]) -> bool:
    return isinstance(record, dict) and number is not None and str(record.get("phase")) == number


def _dict(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) else {}


def _text(value: Any) -> bool:
    return isinstance(value, str) and bool(value)


# ── many phases ────────────────────────────────────────────────────────

def count(claims: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """The counts of FR-10 for the phases of one run."""
    claims = list(claims)
    done = [c for c in claims if c["state"] in C.CLAIM_REPORTED_DONE_STATES]
    counts: dict[str, Any] = {
        "phases": len(claims),
        "reported_done": len(done),
        **{state: sum(1 for c in claims if c["state"] == state) for state in C.CLAIM_STATES},
        "checks": {check: {word: sum(1 for c in done if c["checks"][check] == word) for word in C.CLAIM_WORDS}
                   for check in C.CLAIM_CHECKS},
    }
    return _with_rate(counts)


def total(counts: Iterable[dict[str, Any]]) -> dict[str, Any]:
    """The sum of several counts; the rate comes from the summed counts."""
    counts = list(counts)
    summed: dict[str, Any] = {key: sum(c[key] for c in counts)
                              for key in ("phases", "reported_done", *C.CLAIM_STATES)}
    summed["checks"] = {check: {word: sum(c["checks"][check][word] for c in counts) for word in C.CLAIM_WORDS}
                        for check in C.CLAIM_CHECKS}
    return _with_rate(summed)


def _checked(counts: dict[str, Any]) -> int:
    return counts[C.CLAIM_CONTRADICTED] + counts[C.CLAIM_HELD]


def _with_rate(counts: dict[str, Any]) -> dict[str, Any]:
    checked = _checked(counts)
    counts["rate"] = counts[C.CLAIM_CONTRADICTED] / checked if checked else None
    return counts


# ── the lines (FR-14) ──────────────────────────────────────────────────

def _percent(part: int, whole: int) -> str:
    """One decimal, a half rounded up as the Studio's toFixed does."""
    tenths = (2000 * part + whole) // (2 * whole)
    return f"{tenths // 10}.{tenths % 10}%"


def short(counts: dict[str, Any]) -> str:
    """The two counts of the rate, for a run's line in the list."""
    return f"{counts[C.CLAIM_CONTRADICTED]}/{_checked(counts)}"


def rate_line(counts: dict[str, Any]) -> str:
    """The rate as two counts, and every phase it leaves out."""
    part, whole = counts[C.CLAIM_CONTRADICTED], _checked(counts)
    line = (f"completion claims: {part} of {whole} checked phase{'' if whole == 1 else 's'} contradicted "
            f"({_percent(part, whole) if whole else 'no checked phase'})")
    unrecorded = counts[C.CLAIM_UNDETERMINED]
    if unrecorded:
        line += f"; {unrecorded} more reported done with a check not recorded"
    declared = counts[C.CLAIM_DECLARED_INCOMPLETE]
    if declared:
        line += f"; {declared} said {'it was' if declared == 1 else 'they were'} incomplete"
    if counts[C.CLAIM_NO_HAND_OFF]:
        line += f"; {counts[C.CLAIM_NO_HAND_OFF]} without a hand-off"
    return line


def checks_line(counts: dict[str, Any]) -> str:
    def ratio(check: str) -> str:
        words = counts["checks"][check]
        return f"{words[C.CLAIM_CONTRADICTED]} of {_checked(words)}"

    return (f"per check: {_CHECK_LABELS[C.CLAIM_CHECK_TESTS]} {ratio(C.CLAIM_CHECK_TESTS)}; "
            f"{_CHECK_LABELS[C.CLAIM_CHECK_TASKS]} {ratio(C.CLAIM_CHECK_TASKS)}; "
            f"{_CHECK_LABELS[C.CLAIM_CHECK_REVIEW]} FAIL {ratio(C.CLAIM_CHECK_REVIEW)} (not in the rate)")


def phase_text(claim: dict[str, Any]) -> str:
    words = ", ".join(f"{_CHECK_LABELS[check]} {claim['checks'][check]}" for check in C.CLAIM_CHECKS)
    return f"completion claim: {claim['state']} ({words})"
