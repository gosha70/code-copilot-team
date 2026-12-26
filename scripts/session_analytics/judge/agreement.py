# session_analytics.judge.agreement — how far can the judge be trusted?
#
# The judge's labels are the assumption every downstream number rests on
# (#313). This module measures them: two label sources over the same
# turns — a rubric run against a repeat run (run-to-run agreement) or
# against a person (human agreement) — compared label by label, with the
# sample size beside every figure. A pair counts for a label only when
# BOTH sides said something (non-NULL): "not applicable" and "not sure"
# are not disagreements, and they are not agreements either.
#
# Cohen's kappa is reported next to raw agreement because raw agreement
# is inflated by a label that is almost always false on both sides; kappa
# is zero for two sources that agree only as often as chance would.
#
# The two completion-claim labels (#649) are compared like the others, and
# carry one more figure: how often a reply contradicts the agent saying the
# work is finished, as the judge counts it. It is an estimate, given only
# with a person's agreement beside it and withheld without enough of it.

from __future__ import annotations

from typing import Any, Optional

from .. import constants as C
from ..relational.db import Database
from .contracts import PARSE_OK
from .label_sources import LabelSource, parse_label_source
from .rubric import load_rubric

#: Below this many pairs a figure is shown but not trusted.
MIN_PAIRS = 20

#: One judge run's claim rows whose turn has a parsed heuristic_label row.
_JUDGE_CLAIMS_FROM = (
    f"FROM {C.TBL_HEURISTIC_CLAIM_LABEL} c "
    f"JOIN {C.TBL_HEURISTIC_LABEL} h ON h.turn_id = c.turn_id AND h.rubric_name = c.rubric_name "
    "JOIN copilot_turn t ON t.id = c.turn_id "
    "WHERE c.rubric_name = ? AND h.parse_status = ?"
)


def _read_labels(db: Database, src: LabelSource) -> dict[tuple[int, int], dict[str, Any]]:
    """(session_id, sequence_num) → {label: value, ...} for one source."""
    rubric = load_rubric()
    cols = list(rubric.bool_labels) + ["sentiment", "interaction_quality"]
    if src.kind == C.LABEL_SOURCE_RUBRIC:
        rows = db.query(
            f"SELECT t.session_id, t.sequence_num, {', '.join('h.' + c for c in cols)} "
            f"FROM {C.TBL_HEURISTIC_LABEL} h JOIN copilot_turn t ON t.id = h.turn_id "
            f"WHERE h.rubric_name = ? AND h.parse_status = ?",
            (src.name, "ok"),
        )
    else:
        rows = db.query(
            f"SELECT session_ref, sequence_num, {', '.join(cols)} "
            f"FROM {C.TBL_HUMAN_LABEL} WHERE labeler = ?",
            (src.name,),
        )
    out: dict[tuple[int, int], dict[str, Any]] = {}
    for r in rows:
        out[(int(r[0]), int(r[1]))] = dict(zip(cols, r[2:]))
    return out


def _read_claims(db: Database, src: LabelSource) -> dict[tuple[int, int], dict[str, Any]]:
    """(session_id, sequence_num) → {claim label: value} for one source.
    Read apart from ``_read_labels``: a person can type these two for a
    turn and none of the others. A judge's claim row counts, like its other
    labels, only while the turn's latest answer parsed."""
    cols = list(load_rubric().claim_labels)
    if src.kind == C.LABEL_SOURCE_RUBRIC:
        rows = db.query(
            f"SELECT t.session_id, t.sequence_num, {', '.join('c.' + c for c in cols)} "
            f"{_JUDGE_CLAIMS_FROM}",
            (src.name, PARSE_OK),
        )
    else:
        rows = db.query(
            f"SELECT session_ref, sequence_num, {', '.join(cols)} "
            f"FROM {C.TBL_HUMAN_CLAIM_LABEL} WHERE labeler = ?",
            (src.name,),
        )
    return {(int(r[0]), int(r[1])): dict(zip(cols, r[2:])) for r in rows}


def _as_bool(v: Any) -> Optional[bool]:
    if v is None:
        return None
    return bool(v)


def cohen_kappa(pairs: list[tuple[bool, bool]]) -> Optional[float]:
    """κ for two binary raters; None when undefined (no pairs, or both
    raters constant so chance agreement is 1)."""
    n = len(pairs)
    if n == 0:
        return None
    agree = sum(1 for a, b in pairs if a == b) / n
    pa = sum(1 for a, _ in pairs if a) / n
    pb = sum(1 for _, b in pairs if b) / n
    chance = pa * pb + (1 - pa) * (1 - pb)
    if chance >= 1.0:
        return None
    return round((agree - chance) / (1 - chance), 3)


def _compare(label: str, a: dict, b: dict) -> dict[str, Any]:
    """One label's agreement over the turns both sources labelled."""
    pairs = []
    for key in sorted(set(a) & set(b)):
        x, y = _as_bool(a[key].get(label)), _as_bool(b[key].get(label))
        if x is None or y is None:
            continue
        pairs.append((x, y))
    n = len(pairs)
    agree = sum(1 for x, y in pairs if x == y)
    return {
        "label": label,
        "n": n,
        "agreement": round(agree / n, 3) if n else None,
        "kappa": cohen_kappa(pairs),
        "a_true": sum(1 for x, _ in pairs if x),
        "b_true": sum(1 for _, y in pairs if y),
        "sufficient": n >= MIN_PAIRS,
    }


def _count_claims(db: Database, run: str) -> dict[str, int]:
    """The judge run's user turns that follow a completion claim, how many
    of those it decided, and how many it marks as contradicted."""
    rows = db.query(
        f"SELECT c.{C.LABEL_FOLLOWS_CLAIM}, c.{C.LABEL_CLAIM_CONTRADICTED} "
        f"{_JUDGE_CLAIMS_FROM} AND t.role = ?",
        (run, PARSE_OK, C.ROLE_USER),
    )
    verdicts = [_as_bool(contradicted) for follows, contradicted in rows if _as_bool(follows)]
    return {
        "claims": len(verdicts),
        "decided": sum(1 for v in verdicts if v is not None),
        "contradicted": sum(1 for v in verdicts if v),
    }


def _completion_claims(
    db: Database, a: LabelSource, b: LabelSource, follows: dict[str, Any], contradicted: dict[str, Any]
) -> dict[str, Any]:
    """The estimated rate with what it rests on, or every reason there is
    none. ``follows`` and ``contradicted`` are the two labels' entries of
    this comparison. ``line`` is the one text every surface prints."""
    judges = [s for s in (a, b) if s.kind == C.LABEL_SOURCE_RUBRIC]
    people = [s for s in (a, b) if s.kind == C.LABEL_SOURCE_HUMAN]
    judge = judges[0] if judges else None
    counts = (
        _count_claims(db, judge.name) if judge
        else {"claims": None, "decided": None, "contradicted": None}
    )

    wrong_sources = []
    if not people:
        wrong_sources.append("this compares two judge runs; a person's labels are needed")
    if not judge:
        wrong_sources.append("this compares two people's labels; a judge run is needed")
    too_few = []
    if judge and counts["decided"] < MIN_PAIRS:
        too_few.append(
            f"{counts['decided']} answered completion claims in judge run {judge.name}, {MIN_PAIRS} needed"
        )
    for entry in (follows, contradicted):
        if entry["n"] < MIN_PAIRS:
            too_few.append(f"{entry['n']} turns labelled by both for {entry['label']}, {MIN_PAIRS} needed")
        # Kappa is undefined when every answer of both sides is the same one.
        # With no pairs at all, the reason above has said so.
        if entry["n"] and entry["kappa"] is None:
            too_few.append(
                f"1 distinct answer over the {entry['n']} turns labelled by both for {entry['label']}, "
                "2 needed for a kappa"
            )

    reasons = wrong_sources + too_few
    if reasons:
        rate = None
        shown = wrong_sources + ([f"not enough data ({'; '.join(too_few)})"] if too_few else [])
        line = f"no estimate: {'; '.join(shown)}"
    else:
        rate = counts["contradicted"] / counts["decided"]
        line = (
            f"estimate, interactive sessions: judge run {judge.name} marks {counts['contradicted']} of "
            f"{counts['decided']} answered completion claims as contradicted ({rate:.1%}); "
            f"agreement with {people[0].spec}: claim kappa {follows['kappa']:.2f} over {follows['n']} turns, "
            f"contradiction kappa {contradicted['kappa']:.2f} over {contradicted['n']} turns"
        )
    return {**counts, "min_pairs": MIN_PAIRS, "rate": rate, "reasons": reasons, "line": line}


def agreement(db: Database, a_spec: str, b_spec: str) -> dict[str, Any]:
    """Per-label agreement between two label sources over the turns both
    labelled. Every figure carries its n; ``sufficient`` says whether n
    clears MIN_PAIRS."""
    a_src, b_src = parse_label_source(a_spec), parse_label_source(b_spec)
    a, b = _read_labels(db, a_src), _read_labels(db, b_src)
    shared = sorted(set(a) & set(b))
    rubric = load_rubric()

    a_claims, b_claims = _read_claims(db, a_src), _read_claims(db, b_src)
    labels = [_compare(label, a, b) for label in rubric.bool_labels]
    labels += [_compare(label, a_claims, b_claims) for label in rubric.claim_labels]
    by_label = {entry["label"]: entry for entry in labels}

    sent_pairs = [
        (a[k]["sentiment"], b[k]["sentiment"]) for k in shared
        if a[k].get("sentiment") and b[k].get("sentiment")
    ]
    qual_pairs = [
        (int(a[k]["interaction_quality"]), int(b[k]["interaction_quality"])) for k in shared
        if a[k].get("interaction_quality") is not None and b[k].get("interaction_quality") is not None
    ]
    return {
        "a": a_src.spec,
        "b": b_src.spec,
        "turns_a": len(a),
        "turns_b": len(b),
        "turns_shared": len(shared),
        "min_pairs": MIN_PAIRS,
        "labels": labels,
        "completion_claims": _completion_claims(
            db, a_src, b_src, by_label[C.LABEL_FOLLOWS_CLAIM], by_label[C.LABEL_CLAIM_CONTRADICTED]
        ),
        "sentiment": {
            "n": len(sent_pairs),
            "exact": round(sum(1 for x, y in sent_pairs if x == y) / len(sent_pairs), 3) if sent_pairs else None,
            "sufficient": len(sent_pairs) >= MIN_PAIRS,
        },
        "interaction_quality": {
            "n": len(qual_pairs),
            "within_1": round(sum(1 for x, y in qual_pairs if abs(x - y) <= 1) / len(qual_pairs), 3) if qual_pairs else None,
            "exact": round(sum(1 for x, y in qual_pairs if x == y) / len(qual_pairs), 3) if qual_pairs else None,
            "sufficient": len(qual_pairs) >= MIN_PAIRS,
        },
        "basis": (
            "pairs are turns labelled non-null by both sources; kappa is Cohen's and is "
            "undefined (—) when both sources are constant — e.g. a label neither side "
            "ever fired, where 100% agreement says nothing about the label; under "
            "min_pairs a figure is shown but is not evidence"
        ),
    }


def label_runs(db: Database) -> dict[str, Any]:
    """What can be compared: every rubric run with its parsed-turn count
    and every human labeler with theirs."""
    rubric_rows = db.query(
        f"SELECT rubric_name, COUNT(*), MIN(created_at), MAX(created_at), MAX(judge_id), MAX(judge_model) "
        f"FROM {C.TBL_HEURISTIC_LABEL} WHERE parse_status = ? GROUP BY rubric_name ORDER BY rubric_name",
        ("ok",),
    )
    human_rows = db.query(
        f"SELECT labeler, COUNT(*), MIN(created_at), MAX(created_at) "
        f"FROM {C.TBL_HUMAN_LABEL} GROUP BY labeler ORDER BY labeler",
    )
    return {
        "rubrics": [
            {"source": f"{C.LABEL_SOURCE_RUBRIC}:{r[0]}", "name": r[0], "turns": int(r[1]),
             "first": r[2], "last": r[3], "judge": f"{r[4] or ''}:{r[5] or ''}".strip(":")}
            for r in rubric_rows
        ],
        "humans": [
            {"source": f"{C.LABEL_SOURCE_HUMAN}:{r[0]}", "labeler": r[0], "turns": int(r[1]),
             "first": r[2], "last": r[3]}
            for r in human_rows
        ],
        "min_pairs": MIN_PAIRS,
    }
