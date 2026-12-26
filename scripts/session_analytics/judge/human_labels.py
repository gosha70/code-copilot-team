# session_analytics.judge.human_labels — the 50-turn hand-label loop (#313).
#
# ``sample`` writes a CSV of random turns for a person to label; ``import``
# reads it back into human_label, and the two completion-claim labels (#649)
# into human_claim_label. The turn text in the sample is the SAME
# 500-char content_preview the judge is shown (runner._select_turns reads
# nothing else), so the person and the model judge identical evidence —
# handing the person the full archived text would compare two different
# tasks. Rows are keyed on (session, sequence), the anchor that survives a
# re-ingest; the CSV carries the store's row ids only for a reader's
# convenience.

from __future__ import annotations

import csv
import random
from typing import Any, Optional, TextIO

from .. import constants as C
from ..relational.db import Database, now_iso
from .rubric import load_rubric

_KEY_COLUMNS = ("session_ref", "sequence_num", "session_id", "copilot", "role")
_TEXT_COLUMNS = ("prev_text", "text")
_TRUE = {"true", "t", "yes", "y", "1", "x"}
_FALSE = {"false", "f", "no", "n", "0"}


def sample_columns() -> list[str]:
    rubric = load_rubric()
    return list(_KEY_COLUMNS) + list(_TEXT_COLUMNS) + list(rubric.bool_labels) + list(
        rubric.claim_labels
    ) + ["sentiment", "interaction_quality"]


def write_sample(
    db: Database, fp: TextIO, *, n: int, seed: Optional[int] = None,
    only_labelled_by: Optional[str] = None,
) -> int:
    """``n`` random turns with text, label columns blank, one CSV row each.

    The draw is balanced by role — half user turns, half assistant, as
    far as the store allows — because a store is assistant-heavy (every
    tool call is an assistant turn) and the user-only labels
    (corrects, asks, commands, changes approach) would otherwise have a
    handful of pairs and no evidence. ``only_labelled_by`` (a label
    source) draws from turns that source already labelled — the way to
    get a human sample over exactly the turns a judge run covered.
    Returns the number of rows written.
    """
    from .label_sources import label_source_join

    join, params = "", ()
    if only_labelled_by:
        join, params = label_source_join(only_labelled_by, "t")
    rows = db.query(
        f"""
        SELECT t.session_id, t.sequence_num, s.session_id, s.copilot, t.role,
               t.content_preview,
               (SELECT p.content_preview FROM copilot_turn p
                 WHERE p.session_id = t.session_id AND p.sequence_num = t.sequence_num - 1)
        FROM copilot_turn t
        JOIN copilot_session s ON s.id = t.session_id
        {join}
        WHERE t.content_preview IS NOT NULL AND t.content_preview <> ''
        """,
        params,
    )
    rng = random.Random(seed)
    by_role: dict[str, list] = {}
    for r in rows:
        by_role.setdefault(str(r[4]), []).append(r)
    chosen = _balanced_draw(rng, by_role, n)
    chosen.sort(key=lambda r: (int(r[0]), int(r[1])))
    writer = csv.writer(fp)
    cols = sample_columns()
    writer.writerow(cols)
    blanks = [""] * (len(cols) - len(_KEY_COLUMNS) - len(_TEXT_COLUMNS))
    for session_ref, seq, native_id, copilot, role, text, prev in chosen:
        writer.writerow(
            [session_ref, seq, native_id, copilot, role, prev or "", text or ""] + blanks
        )
    return len(chosen)


def _balanced_draw(rng: random.Random, by_role: dict[str, list], n: int) -> list:
    """Up to ``n`` rows, an equal share per role; a role short of its
    share gives what it has and the rest is filled from the others."""
    roles = sorted(by_role)
    pools = {role: list(by_role[role]) for role in roles}
    for pool in pools.values():
        rng.shuffle(pool)
    chosen: list = []
    remaining = n
    active = [r for r in roles if pools[r]]
    while remaining > 0 and active:
        share = max(1, remaining // len(active))
        for role in list(active):
            take = pools[role][:share]
            pools[role] = pools[role][share:]
            chosen.extend(take)
            remaining -= len(take)
            if not pools[role]:
                active.remove(role)
            if remaining <= 0:
                break
    return chosen[:n]


class HumanLabelImportError(ValueError):
    pass


def _cell_bool(value: str, *, column: str, line: int) -> Optional[bool]:
    v = (value or "").strip().lower()
    if v == "":
        return None
    if v in _TRUE:
        return True
    if v in _FALSE:
        return False
    raise HumanLabelImportError(f"line {line}: {column} must be true/false/blank, got {value!r}")


def _upsert(db: Database, table: str, key: dict[str, Any], values: dict[str, Any]) -> None:
    cols = list(key) + list(values)
    db.execute(
        f"INSERT INTO {table} ({', '.join(cols)}) VALUES ({', '.join('?' for _ in cols)}) "
        f"ON CONFLICT ({', '.join(key)}) DO UPDATE SET {', '.join(f'{c}=excluded.{c}' for c in values)}",
        list(key.values()) + list(values.values()),
    )


def _withdraw(db: Database, table: str, key: dict[str, Any]) -> bool:
    """Delete the labeler's row for the turn; whether there was one."""
    where = " AND ".join(f"{c} = ?" for c in key)
    params = list(key.values())
    if db.query_one(f"SELECT 1 FROM {table} WHERE {where}", params) is None:
        return False
    db.execute(f"DELETE FROM {table} WHERE {where}", params)
    return True


def import_labels(db: Database, fp: TextIO, *, labeler: str) -> dict[str, Any]:
    """Read a filled-in sample back into human_label and, for the two
    completion-claim labels, human_claim_label, under ``labeler``.

    Blank cells stay NULL. A row whose turn no longer exists (the store
    was re-ingested and the session dropped) is reported, not written.
    Re-importing the same file overwrites that labeler's rows, and a row
    left entirely blank WITHDRAWS an earlier answer for that turn — a
    person clearing a label must not leave the old one counting.

    Nothing else deletes an answer. A row that fills only one table's
    cells leaves the other table's row as it is, and a table none of whose
    columns are in the CSV (a sample from before the claim labels, or one
    cut down to them) is not touched, not even by a blank row.
    """
    if not labeler.strip():
        raise HumanLabelImportError("labeler must not be empty")
    rubric = load_rubric()
    reader = csv.DictReader(fp)
    present = set(reader.fieldnames or [])
    bool_cols, claim_cols = list(rubric.bool_labels), list(rubric.claim_labels)
    has_labels = bool(present.intersection(bool_cols + ["sentiment", "interaction_quality"]))
    has_claims = bool(present.intersection(claim_cols))
    needed = ["session_ref", "sequence_num"] + (claim_cols if has_claims else [])
    # A label column under an altered name would read as blank, and a blank row
    # deletes answers.
    names = {*needed, *bool_cols, *claim_cols, "sentiment", "interaction_quality"}
    altered = sorted(h for h in present - names if h and h.strip().lower() in names)
    if altered:
        raise HumanLabelImportError(f"CSV has altered column names: {', '.join(map(repr, altered))}")
    missing = [c for c in needed if c not in present]
    if missing:
        raise HumanLabelImportError(f"CSV is missing columns: {', '.join(missing)}")
    written, claims_written, skipped, unlabelled, withdrawn = 0, 0, 0, 0, 0
    for i, row in enumerate(reader, start=2):
        try:
            session_ref, seq = int(row["session_ref"]), int(row["sequence_num"])
        except (TypeError, ValueError):
            raise HumanLabelImportError(f"line {i}: session_ref and sequence_num must be integers")
        exists = db.query_one(
            "SELECT 1 FROM copilot_turn WHERE session_id = ? AND sequence_num = ?", (session_ref, seq)
        )
        if exists is None:
            skipped += 1
            continue
        bools = {c: _cell_bool(row.get(c, ""), column=c, line=i) for c in bool_cols}
        claims = {c: _cell_bool(row.get(c, ""), column=c, line=i) for c in claim_cols}
        sentiment = (row.get("sentiment") or "").strip().upper() or None
        if sentiment and sentiment not in rubric.sentiment_values:
            raise HumanLabelImportError(
                f"line {i}: sentiment must be one of {', '.join(rubric.sentiment_values)} or blank"
            )
        q_raw = (row.get("interaction_quality") or "").strip()
        quality: Optional[int] = None
        if q_raw:
            try:
                quality = int(q_raw)
            except ValueError:
                raise HumanLabelImportError(f"line {i}: interaction_quality must be an integer or blank")
            if not rubric.quality_min <= quality <= rubric.quality_max:
                raise HumanLabelImportError(
                    f"line {i}: interaction_quality must be {rubric.quality_min}–{rubric.quality_max}"
                )
        key = {"session_ref": session_ref, "sequence_num": seq, "labeler": labeler}
        labelled = any(v is not None for v in [*bools.values(), sentiment, quality])
        claimed = any(v is not None for v in claims.values())
        if not labelled and not claimed:
            had_labels = has_labels and _withdraw(db, C.TBL_HUMAN_LABEL, key)
            had_claims = has_claims and _withdraw(db, C.TBL_HUMAN_CLAIM_LABEL, key)
            if had_labels or had_claims:
                withdrawn += 1
            else:
                unlabelled += 1
            continue
        if labelled:
            _upsert(db, C.TBL_HUMAN_LABEL, key, {
                **bools, "sentiment": sentiment, "interaction_quality": quality, "created_at": now_iso(),
            })
            written += 1
        if claimed:
            _upsert(db, C.TBL_HUMAN_CLAIM_LABEL, key, {**claims, "created_at": now_iso()})
            claims_written += 1
    db.commit()
    return {
        "labeler": labeler, "written": written, "claims_written": claims_written, "withdrawn": withdrawn,
        "skipped_missing_turn": skipped, "left_blank": unlabelled,
    }
