# session_analytics.snapshot.page — the snapshot's HTML (#571).
#
# Rendered when it is exported: no script, no request. ``Html`` marks text
# that is markup already; everything else is escaped on its way in, so stored
# text can only ever be text. The data is in the page a second time, as JSON
# in a <pre>, escaped the same way.

from __future__ import annotations

import html
import json
from typing import Any, Iterable, Mapping, Optional, Sequence

from .. import constants as C

CSP = "default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"
DATA_ID = "snapshot-data"
EMPTY = "—"

_STYLE = """
:root{color-scheme:light dark}
body{font:14px/1.5 system-ui,sans-serif;margin:0 auto;max-width:72rem;padding:1.5rem;background:#f8fafc;color:#0f172a}
h1{font-size:1.4rem;margin:0 0 1rem}h2{font-size:1.05rem;margin:1.75rem 0 .5rem}
.banner{border:1px solid #f59e0b;background:#fffbeb;color:#78350f;border-radius:.5rem;padding:.75rem 1rem;margin-bottom:1.5rem}
.banner strong{display:block;font-size:1rem}.banner p{margin:.25rem 0 0}
.wrap{overflow-x:auto}table{border-collapse:collapse;width:100%;background:#fff}
th,td{border:1px solid #e2e8f0;padding:.35rem .55rem;text-align:left;vertical-align:top}th{background:#f1f5f9}
dl{display:grid;grid-template-columns:max-content 1fr;gap:.2rem 1rem;margin:0}dt{color:#475569}dd{margin:0;overflow-wrap:anywhere}
details{margin:.5rem 0}summary{cursor:pointer}
pre{white-space:pre-wrap;overflow-wrap:anywhere;background:#f1f5f9;padding:.75rem;border-radius:.375rem}
@media(prefers-color-scheme:dark){body{background:#0f172a;color:#e2e8f0}table{background:#1e293b}th,pre{background:#334155}
th,td{border-color:#475569}dt{color:#94a3b8}a{color:#93c5fd}.banner{background:#451a03;color:#fde68a}}
"""


class Html(str):
    """Markup this module wrote. Stored text is never one of these."""


def esc(value: Any) -> Html:
    """Any value as page text: an ``Html`` as it is, the rest escaped."""
    if isinstance(value, Html):
        return value
    if value is None or value == "" or value == []:
        return Html(EMPTY)
    if isinstance(value, bool):
        return Html("yes" if value else "no")
    if isinstance(value, (list, tuple)):
        return Html(", ".join(esc(v) for v in value))
    return Html(html.escape(str(value), quote=True))


def join(parts: Iterable[Any]) -> Html:
    return Html("".join(esc(p) for p in parts if p is not None))


def tag(name: str, *body: Any, **attrs: str) -> Html:
    rendered = "".join(f' {k.rstrip("_")}="{html.escape(str(v), quote=True)}"' for k, v in attrs.items())
    return Html(f"<{name}{rendered}>{join(body)}</{name}>")


def table(headers: Sequence[str], rows: Iterable[Sequence[Any]], empty: str) -> Html:
    body = [tag("tr", *(tag("td", esc(c)) for c in row)) for row in rows]
    if not body:
        return tag("p", empty)
    head = tag("thead", tag("tr", *(tag("th", h) for h in headers)))
    return tag("div", tag("table", head, tag("tbody", *body)), class_="wrap")


def facts(items: Iterable[tuple[str, Any]]) -> Html:
    return tag("dl", *(join((tag("dt", k), tag("dd", esc(v)))) for k, v in items))


def section(title: str, *body: Any) -> Html:
    return tag("section", tag("h2", title), *body)


# ── figures, rounded where Studio rounds; the JSON has the exact value ──

def usd(value: Optional[float]) -> Optional[str]:
    if value is None:
        return None
    return f"${value:.2f}" if value == 0 or abs(value) >= 0.01 else f"${value:.4f}"


def seconds(value: Optional[float]) -> Optional[str]:
    if value is None:
        return None
    if value < 60:
        return f"{value:.1f}s"
    minutes, rest = divmod(int(round(value)), 60)
    return f"{minutes}m {rest}s" if minutes < 60 else f"{minutes // 60}h {minutes % 60}m"


def exact(value: Any) -> Any:
    """A decision-bearing figure, as Studio shows it: not rounded."""
    return repr(value) if isinstance(value, float) else value


# ── the views ───────────────────────────────────────────────────────────

def _session_facts(s: Mapping[str, Any]) -> list[tuple[str, Any]]:
    cov = s["cost_coverage"]
    cost = usd(s["cost_usd"])
    if cost and not cov["complete"]:
        cost = f"{cost} ({cov['priced_turns']} of {cov['priceable_turns']} turns priced)"
    return [
        ("Session", s["id"]), ("Copilot", s["copilot"]), ("Project", s["project_path"]), ("Model", s["model"]),
        ("Phase", s["phase"]), ("Started", s["started_at"]), ("Ended", s["ended_at"]),
        ("Duration", seconds(s["duration_seconds"])), ("Active time", seconds(s["active_seconds"])),
        ("Turns", s["turn_count"]), ("Tool calls", s["tool_call_count"]), ("Errors", s["error_count"]),
        ("Cost", cost), ("CLI version", s["cli_version"]), ("CCT version", s["cct_version"]),
        ("Harness changed during the session", s["harness_mixed"]),
    ]


def sessions(data: Mapping[str, Any]) -> Html:
    if "session" in data:
        return _session(data["session"])
    headers = ("Session", "Copilot", "Project", "Model", "Started", "Duration", "Turns", "Tools", "Errors", "Cost")
    rows = (
        (s["id"], s["copilot"], s["project_path"], s["model"], s["started_at"], seconds(s["duration_seconds"]),
         s["turn_count"], s["tool_call_count"], s["error_count"], usd(s["cost_usd"]))
        for s in data["sessions"]
    )
    return section(
        "Sessions", tag("p", f"Showing {data['shown']} of {data['total']}, newest first."),
        table(headers, rows, "No sessions."),
    )


def _session(s: Mapping[str, Any]) -> Html:
    latency = s["latency"]
    parts = [section("Session", facts(_session_facts(s)))]
    if latency:
        parts.append(section("Response time", facts([
            ("Measured turns", latency["measured_turns"]), ("Median", seconds(latency["p50"])),
            ("90th percentile", seconds(latency["p90"])), ("Slowest", seconds(latency["max"])),
        ])))
    parts.append(section("Tools", table(("Tool", "Calls"), ((t["tool"], t["count"]) for t in s["tool_usage"]), "None.")))
    parts.append(section("Errors", table(
        ("Type", "Tool"), ((e["error_type"], e["tool_name"]) for e in s["errors"]), "None.")))
    parts.append(section("Turns", *(_turn(t) for t in s["turns"])))
    return join(parts)


def _turn(t: Mapping[str, Any]) -> Html:
    head = [f"{t['sequence_num']}. {t['role']}"]
    if t["is_sidechain"]:
        head.append("subagent")
    if t["tool_calls"]:
        head.append(f"{len(t['tool_calls'])} tool call(s)")
    calls = table(
        ("Tool", "Status", "Error", "Duration", "Output length"),
        ((c["tool_name"], c["status"] if c["has_result"] else "no result", c["is_error"],
          seconds(c["duration_seconds"]), c["output_length"]) for c in t["tool_calls"]),
        "No tool calls.",
    )
    text = tag("pre", t["content_preview"]) if t.get("content_preview") else None
    return tag("details", tag("summary", " · ".join(head)), facts([
        ("Time", t["timestamp"]), ("Since the previous turn", seconds(t["latency_seconds"])),
        ("Sentiment", t["sentiment"]), ("Interaction quality", t["interaction_quality"]),
    ]), text, calls)


def _pr(run: Mapping[str, Any]) -> Any:
    pr = run["pr"]
    if not pr or pr["number"] is None:
        return None
    label = f"#{pr['number']}"
    return tag("a", label, href=pr["url"], rel="noreferrer") if pr["url"] else label


def _run_cost(run: Mapping[str, Any]) -> str:
    cost, cap = run["cost"], run["caps"]["cost_usd"]
    line = f"{usd(cost['metered_usd'])} metered"
    if cost["estimated_usd"]:
        line += f" + {usd(cost['estimated_usd'])} estimated"
    return line + (f" of a {usd(cap)} cap" if cap is not None else "")


def _phases_done(run: Mapping[str, Any]) -> str:
    planned = run["phases"]["planned"]
    return f"{run['phases']['done']} of {'?' if planned is None else planned}"


def runs(data: Mapping[str, Any]) -> Html:
    if "run" in data:
        return _run(data["run"])
    rows = (
        (r["feature_id"], r["started_at"], r["outcome"] or r["status"], r["disposition"]["reason"], _phases_done(r),
         _run_cost(r), _pr(r), (r["verdict"] or {}).get("verdict"), r["key"])
        for r in data["runs"]
    )
    summary = data["summary"]
    return join((
        section("Summary", facts([
            ("Runs", summary["total"]),
            *((f"Outcome: {k}", v) for k, v in sorted(summary["by_outcome"].items())),
            ("No outcome yet", summary["no_outcome"]),
        ])),
        section("Auto-build runs", table(
            ("Feature", "Started", "Outcome", "Reason", "Phases done", "Cost", "PR", "Human verdict", "Run id"),
            rows, "No runs.")),
    ))


def _run(r: Mapping[str, Any]) -> Html:
    results = (r["verifiers"]["results"] or {}).get("frs") or []
    return join((
        section("Run", facts([
            ("Feature", r["feature_id"]), ("Run id", r["key"]), ("Profile", r["profile"]), ("Backend", r["backend"]),
            ("Branch", r["branch"]), ("Outcome", r["outcome"]), ("Status", r["status"]),
            ("Stopped for", r["disposition"]["reason"]), ("In phase", r["disposition"]["phase"]),
            ("Started", r["started_at"]), ("Elapsed", seconds(r["elapsed_sec"])), ("Cost", _run_cost(r)),
            ("Escalations", r["escalations"]), ("Pull request", _pr(r)),
            ("Human verdict", (r["verdict"] or {}).get("verdict")),
        ])),
        section("Phases", table(
            ("Phase", "Title", "Status", "Review", "Rounds", "Fix sessions", "Commits"),
            ((p["n"], p["title"], p["status"], p["review_verdict"], p["rounds"], p["fix_sessions"], p["commits"])
             for p in r["phases"]["items"]), "No phase started.")),
        section("Requirements", table(
            ("Requirement", "Green"), ((f["fr"], f["green"]) for f in results), "Verifiers not run.")),
        section("Earlier stops", table(
            ("Reason", "Phase", "Time"),
            ((t["reason"], t["phase"], t["created"]) for t in r["earlier_terminations"]), "None.")),
        section("Events", table(("Time", "Event"), ((e["ts"], e["event"]) for e in r["events"]), "None recorded.")),
    ))


def benchmark(data: Mapping[str, Any]) -> Html:
    return join((
        section("Coverage", facts([
            ("Sessions", data["sessions_total"]), ("Linked to a benchmark", data["sessions_linked"]),
            ("Not linked", data["sessions_unlinked"]),
            ("Benchmark attempts linked", data["distinct_benchmark_attempts"]),
        ])),
        section("By result", table(
            ("Result", "Attempts", "Linked sessions", "Cost", "Average duration"),
            ((r["result"], r["attempts"], r["linked_sessions"], usd(r["total_cost_usd"]),
              seconds(r["avg_duration_seconds"])) for r in data["by_result"]), "No benchmark results.")),
    ))


def routing(data: Mapping[str, Any]) -> Html:
    if "report" in data:
        return _evidence_set(data)
    cal, report = data["calibration"], data["calibration"]["report"]
    evaluation = cal["evaluation"]
    gates = (report or {}).get("gates") or []
    return join((
        section("Calibration", facts([
            ("State", cal["state"]), ("Reason", cal["reason"]), ("Calibrated", report and report["calibrated"]),
            ("Evaluation present", evaluation["present"]), ("Evaluation stale", evaluation["stale"]),
            ("Stale because", evaluation["stale_reasons"]), ("Agreement", exact(evaluation["agreement"])),
            ("False downgrade rate", exact(evaluation["false_downgrade_rate"])),
        ]), table(("Gate", "Status", "Measured", "Threshold", "Reason"),
                  ((g["id"], g["status"], exact(g["measured"]), exact(g["threshold"]), g["reason"]) for g in gates),
                  "No gates.")),
        section("Evidence sets", table(
            ("Set", "State", "Tasks", "Arms", "Pareto", "Records"),
            ((s.get("set_id") or s.get("label"), s.get("code") or s["state"], s.get("tasks"), s.get("arms"),
              s.get("pareto_status"), s.get("record_count")) for s in data["sets"]), "No evidence sets.")),
    ))


def _task_figure(cell: Optional[Mapping[str, Any]]) -> Optional[str]:
    return None if cell is None else f"Q {exact(cell['quality'])} · cost {exact(cell['cost'])}"


def _evidence_set(data: Mapping[str, Any]) -> Html:
    rep = data["report"]
    arms = sorted(rep["arms"].items())
    tasks = sorted({t for _, a in arms for t in a["tasks"]})
    metrics = sorted({m for _, a in arms for m in a["metrics"]})
    return join((
        section("Evidence set", facts([
            ("Set", data["set_id"]), ("Records", data["record_count"]), ("Quality function", rep["quality_fn"]),
            ("Cost basis", rep["cost_basis"]), ("Task set", rep["fingerprint"]["task_set_revision"]),
            ("Pareto", rep["pareto"]["status"]), ("Pareto reason", rep["pareto"].get("reason")),
        ])),
        section("Arms", table(
            ("Arm", "Quality", "Cost", *metrics),
            ((name, exact(a["quality"]),
              exact(a["cost"]["value"]) if a["cost"]["status"] == "ok" else a["cost"].get("reason"),
              *(exact(a["metrics"].get(m)) for m in metrics)) for name, a in arms), "No arms.")),
        section("Tasks", table(
            ("Task", *(name for name, _ in arms)),
            ((t, *(_task_figure(a["tasks"].get(t)) for _, a in arms)) for t in tasks), "No tasks.")),
        section("Recommendations", table(
            ("Task", "Outcome", "Suggested", "Confidence", "Best possible quality", "Its cost"),
            ((r["task_id"], r["outcome"], r["suggested"] and r["suggested"]["profile_id"], r["confidence"]["grade"],
              exact(r["oracle_ceiling"]["quality"]), exact(r["oracle_ceiling"]["cost"]))
             for r in data["recommendations"]), "None.")),
    ))


RENDERERS = {
    C.SNAPSHOT_SESSIONS: sessions, C.SNAPSHOT_RUNS: runs,
    C.SNAPSHOT_ROUTING: routing, C.SNAPSHOT_BENCHMARK: benchmark,
}


def _banner(meta: Mapping[str, Any]) -> Html:
    what = f"View: {meta['view']}" + (f", id {meta['id']}" if meta["id"] is not None else "")
    contains = (
        "It contains session text: short previews of what people and the assistant wrote."
        if meta["session_text"] else "Session text is left out."
    )
    return tag(
        "div", tag("strong", "Snapshot, does not refresh"),
        tag("p", f"Taken {meta['exported_at']} from a {meta['store']} store by CCT {meta['cct_version']}. {what}."),
        tag("p", f"{contains} Error messages, tool inputs and outputs, and developer ids are never included. "
                 f"Sessions left out because their project opted out: {meta['sessions_left_out']}."),
        class_="banner",
    )


def render(meta: Mapping[str, Any], data: Mapping[str, Any]) -> str:
    title = f"Session Analytics snapshot: {meta['view']}"
    document = json.dumps({"snapshot": meta, "data": data}, indent=2, ensure_ascii=False, allow_nan=False)
    body = tag(
        "body", tag("h1", title), _banner(meta), RENDERERS[meta["view"]](data),
        section("Data", tag("details", tag("summary", "The same figures as JSON, at full precision"),
                            tag("pre", document, id=DATA_ID))),
    )
    return (
        '<!DOCTYPE html>\n<html lang="en"><head><meta charset="utf-8">'
        f'<meta http-equiv="Content-Security-Policy" content="{html.escape(CSP, quote=True)}">'
        '<meta name="viewport" content="width=device-width, initial-scale=1">'
        f'<meta name="referrer" content="no-referrer">{tag("title", title)}<style>{_STYLE}</style></head>{body}</html>\n'
    )
