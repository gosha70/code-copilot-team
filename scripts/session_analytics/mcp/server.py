# session_analytics.mcp.server — FastMCP adapter over tools.py / resources.py.
#
# Lazily imports the `mcp` SDK so importing this module (and the unit suite)
# does not require it. Each tool/resource call opens a short-lived DB
# connection against the configured DSN — read-only, local.

from __future__ import annotations

from typing import Any, Optional

from ..config import load_config
from .. import constants as C
from ..ingest.redaction import OutboundPolicy
from ..relational.db import SQLITE_MODE_RW, Database
from . import resources, tools

SERVER_NAME = "session-analytics"


def build_server(dsn: str, kuzu_path: str = "", idle_cutoff_seconds: Optional[int] = None):
    """Construct (but do not run) a FastMCP server bound to ``dsn``.

    ``kuzu_path`` is the CALLER'S resolved graph path (#287 T3): the
    ``similar_sessions`` and ``session_clusters`` tools read stored
    SIMILAR_TO edges from it, non-creating — an empty/absent path
    yields a prerequisite result, never a freshly created store.

    ``idle_cutoff_seconds`` is the cutoff whose stored active time the
    session tools read; ``run`` resolves it once at startup, and None
    reads the configured one on each call.
    """
    from mcp.server.fastmcp import FastMCP  # lazy: only needed to serve

    server = FastMCP(SERVER_NAME)

    # A tool never creates the store; ``run`` does, once, at startup.
    def _db() -> Database:
        return Database.connect(dsn, sqlite_mode=SQLITE_MODE_RW)

    # Every answer here goes to an MCP client, off the machine: the
    # outbound floor (#457) leaves out opted-out projects' sessions and
    # sends a marker for text whose project was tightened after ingest.
    def _policy(db: Database) -> OutboundPolicy:
        return OutboundPolicy.load(db)

    def _refused(session_id: int) -> dict[str, Any]:
        return {"error": f"session {int(session_id)} is not available: its project is opted out"}

    def _session_refs(obj: Any) -> set[int]:
        """Every session row id a thread view names, at any depth."""
        found: set[int] = set()
        if isinstance(obj, dict):
            for k, v in obj.items():
                if k == "session_ref" and isinstance(v, int):
                    found.add(v)
                else:
                    found |= _session_refs(v)
        elif isinstance(obj, list):
            for v in obj:
                found |= _session_refs(v)
        return found

    # ── tools ──────────────────────────────────────────────────────────
    @server.tool()
    def search_sessions(
        query: str = "", copilot: str = "", date_from: str = "",
        date_to: str = "", limit: int = 20, tag: str = "", developer: str = "",
        model: str = "", tool: str = "", min_cost: Optional[float] = None,
        max_cost: Optional[float] = None, label: str = "", harness: str = "",
    ) -> list[dict[str, Any]]:
        """Find sessions by keyword/workspace + optional filters (#371 A2):
        copilot; a date range (date_to names the whole day); tag (favorite,
        todo, analyzed); developer; model; tool (at least one call to it);
        min/max PRICED cost (a session with no priced turn matches neither);
        label (a packaged-rubric boolean true on at least one turn);
        harness (#371 A4b) as `mixed`, `unstamped`, `absent:<dimension>`
        or `<dimension>:<value>`."""
        db = _db()
        try:
            policy = _policy(db)
            return [
                s for s in tools.search_sessions(
                    db, query or None, copilot=copilot or None,
                    date_from=date_from or None, date_to=date_to or None, limit=limit,
                    tag=tag or None, developer=developer or None, model=model or None,
                    tool=tool or None, min_cost=min_cost, max_cost=max_cost, label=label or None,
                    harness=harness or None, idle_cutoff_seconds=idle_cutoff_seconds,
                )
                if policy.keeps(s["id"])
            ]
        finally:
            db.close()

    @server.tool()
    def list_expectations(feature_id: str = "", attempt_id: str = "", limit: int = 20) -> dict[str, Any]:
        """#371 A5: what each stored auto-build run was required to achieve
        (its spec's FRs, frozen at admission) and how it came out. Each
        expectation is met / not_met / unknown, or unevaluated when the run
        left no recoverable consolidated result. `rate` is met/evaluated
        and is null — never 0 — when nothing was evaluated."""
        from .. import expectations as exp

        db = _db()
        try:
            return {
                "runs": exp.list_runs(
                    db, feature_id=feature_id or None,
                    attempt_id=attempt_id or None, limit=max(1, min(int(limit), 200)),
                )
            }
        finally:
            db.close()

    @server.tool()
    def session_thread(session_ref: int) -> dict[str, Any]:
        """#371 A6: a session's lineage — which session it was resumed
        from — proven by turn identifiers the transcript preserves, never
        inferred from timing.

        The thread is a TREE over the edges, not a list: comparable
        members nest, and two incomparable descendants are siblings with
        no ordering between them, because the order is partial. A member
        with several ancestors is listed apart, in `joins`.

        Read three fields before concluding anything from an empty
        answer. `lineage_support` says whether this source can express
        lineage at all — an `aider` session cannot, so a blank is not a
        finding. `assessment` says what the store can show for the known
        sources: `unassessed` means no completed assessment is stored
        (usually a pre-A6 session awaiting `threads --backfill`),
        `incomplete` means a source could not be read. `no_ancestor_found` is true
        ONLY when native lineage was fully assessed and readable and
        nothing was found.

        `relation_candidates` are pairs the rule could not order, or
        could not tell apart; they are session-level because such a pair
        creates no edge and no thread. A `direction_ambiguous` candidate
        is NOT a proposal to merge — the two sources genuinely differ."""
        from .. import threads as th

        db = _db()
        try:
            policy = _policy(db)
            if not policy.keeps(session_ref):
                return _refused(session_ref)
            view = th.thread_view(db, int(session_ref))
            # A thread names its members' sessions; one from an opted-out
            # project makes the whole view unavailable rather than a tree
            # with a hole that still identifies it.
            if any(not policy.keeps(ref) for ref in _session_refs(view)):
                return {
                    "error": "this session's thread includes a session from an opted-out project",
                    "session_ref": int(session_ref),
                }
            return view
        except th.SessionNotFound:
            # Distinct from a session that cannot be threaded.
            return {"error": "session not found", "session_ref": int(session_ref)}
        finally:
            db.close()

    @server.tool()
    def compare_harness_versions(by: str = "") -> dict[str, Any]:
        """#371 A4b: sessions grouped by one dimension of the harness they
        ran under (instructions_digest, cct_sha, cct_version, cli_version,
        providers_digest), with turns, errors, priced cost and the packaged
        rubric's quality and rates per group. `mixed`, `absent` and
        `unstamped` are named rows; judge figures are null, not zero,
        without labels."""
        from ..api import dashboard
        from ..config import load_config

        db = _db()
        try:
            return dashboard.harness_aggregates(
                db, noise=load_config().noise, by=by or C.HARNESS_DIMENSIONS[0]
            )
        finally:
            db.close()

    @server.tool()
    def get_session_details(session_id: int) -> dict[str, Any]:
        """Full turn/tool/error breakdown for one session."""
        db = _db()
        try:
            policy = _policy(db)
            if not policy.keeps(session_id):
                return _refused(session_id)
            details = tools.get_session_details(db, session_id, idle_cutoff_seconds=idle_cutoff_seconds)
            if "error" in details:
                return details
            # Archived text is judged by its row's own recorded mode: after a
            # tightening and `ingest --full` the session is re-recorded (so it
            # is not floored), but its rows keep their mode until
            # `archive --full`. Everything else is rewritten by the re-ingest.
            floored = policy.floors(session_id)
            modes = tools.archived_modes(db, session_id)
            if not floored and not any(policy.archive_floors(session_id, m) for m in modes.values()):
                return details

            def text(value: Optional[str]) -> Optional[str]:
                return policy.text(session_id, value)

            for turn in details["turns"]:
                turn["content"] = policy.archived_text(session_id, turn["content"], modes.get(turn["sequence_num"]))
                if not floored:
                    continue
                turn["content_preview"] = text(turn["content_preview"])
                for call in turn["tool_calls"]:
                    call["input_preview"] = text(call["input_preview"])
                    call["error_message"] = text(call["error_message"])
            if floored:
                for err in details["errors"]:
                    err["message"] = text(err["message"])
                    err["error_type"] = policy.error_type(session_id, err["error_type"])
            return details
        finally:
            db.close()

    @server.tool()
    def analyze_patterns(
        workspace: str = "", tool: str = "", error_type: str = ""
    ) -> dict[str, Any]:
        """Aggregate tool-usage + error patterns across sessions."""
        db = _db()
        try:
            policy = _policy(db)
            out = tools.analyze_patterns(
                db, workspace=workspace or None, tool=tool or None,
                error_type=error_type or None,
                outbound_filter=policy.project_filter_sql("s.project_path"),
            )
            out["errors"] = policy.error_types(out["errors"])
            return out
        finally:
            db.close()

    @server.tool()
    def compare_approaches(task_description: str, limit: int = 10) -> list[dict[str, Any]]:
        """Find similar past sessions and report their KPI outcomes."""
        db = _db()
        try:
            policy = _policy(db)
            return [
                s for s in tools.compare_approaches(db, task_description, limit=limit)
                if policy.keeps(s["id"])
            ]
        finally:
            db.close()

    @server.tool()
    def similar_sessions(session_id: int, limit: int = 10) -> dict[str, Any]:
        """Embedding-based neighbors for one session, from stored
        SIMILAR_TO edges (basis: "embedding"; snapshot of the last
        completed `similar` pass)."""
        db = _db()
        try:
            policy = _policy(db)
            if not policy.keeps(session_id):
                return _refused(session_id)
            out = tools.similar_sessions(db, kuzu_path, session_id, limit=limit)
            if "neighbors" in out:
                out["neighbors"] = [
                    n for n in out["neighbors"]
                    if policy.keeps_key(n["session_key"]) and policy.keeps(n["id"])
                ]
            return out
        finally:
            db.close()

    @server.tool()
    def session_clusters(
        session_id: Optional[int] = None, limit: int = 10,
    ) -> dict[str, Any]:
        """Clusters of mutually-reachable similar sessions from stored
        SIMILAR_TO edges (basis: "embedding"). With session_id: that
        session's cluster, or an honest "unclustered". Without it:
        clusters largest first. Clusters are UNNAMED and transitive —
        membership does not assert all-pairs similarity."""
        db = _db()
        try:
            policy = _policy(db)
            if session_id is not None and not policy.keeps(session_id):
                return _refused(session_id)
            out = tools.session_clusters(db, kuzu_path, session_id, limit=limit)

            def kept(cluster: Optional[dict[str, Any]]) -> Optional[dict[str, Any]]:
                # Members are session keys and the identity is the smallest
                # one: an opted-out member is dropped from both. `size`
                # stays the cluster's true size (a total, #457).
                if cluster is None:
                    return None
                members = [m for m in cluster["members"] if policy.keeps_key(m)]
                if not members:
                    return None
                return {**cluster, "members": members, "identity": min(members)}

            if "clusters" in out:
                out["clusters"] = [c for c in (kept(c) for c in out["clusters"]) if c]
            if out.get("cluster") is not None:
                out["cluster"] = kept(out["cluster"])
            return out
        finally:
            db.close()

    # ── resources ──────────────────────────────────────────────────────
    @server.resource("history://recent-errors")
    def recent_errors() -> dict[str, Any]:
        db = _db()
        try:
            return resources.recent_errors(db, outbound=_policy(db))
        finally:
            db.close()

    @server.resource("history://tool-stats")
    def tool_stats() -> dict[str, Any]:
        db = _db()
        try:
            return resources.tool_stats(db)
        finally:
            db.close()

    @server.resource("history://session-summary")
    def session_summary() -> dict[str, Any]:
        db = _db()
        try:
            policy = _policy(db)
            out = resources.session_summary(db)
            out["sessions"] = [s for s in out["sessions"] if policy.keeps(s["id"])]
            return out
        finally:
            db.close()

    return server


def run(dsn: str = "", kuzu_path: str = "") -> None:
    """Run the MCP server over stdio."""
    cfg = None
    resolved = dsn
    resolved_kuzu = kuzu_path
    if not resolved or not resolved_kuzu:
        cfg = load_config()
        resolved = resolved or cfg.dsn
        resolved_kuzu = resolved_kuzu or cfg.kuzu_path
    if not resolved:
        raise ValueError("no database configured for the MCP server (see --db).")

    # ONCE, at startup, exactly as create_app does. Every tool here only
    # OPENS the store, so without this a server started against an older
    # store comes up healthy and then fails inside a tool with "no such
    # table" — a schema problem reported as a query error, long after the
    # moment that could have explained it. SchemaMismatch is deliberately
    # not caught: the CLI's centralized handler prints the one remedy.
    from ..relational.db import Database, apply_ddl

    bootstrap = Database.connect(resolved)
    try:
        apply_ddl(bootstrap)
    finally:
        bootstrap.close()

    server = build_server(resolved, resolved_kuzu, int(load_config().idle_cutoff_seconds))
    server.run()  # FastMCP defaults to stdio transport
