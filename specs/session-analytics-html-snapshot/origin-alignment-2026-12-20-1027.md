# Origin alignment check — session-analytics-html-snapshot

Checked 2026-12-20, before implementation.

Origin: issue #571, and the owner's order of work on 2026-12-20.

Origin claim:
> One self-contained HTML file per Studio view (sessions, runs, routing,
> benchmark), with the data embedded as JSON, a banner with the export time
> and "snapshot, does not refresh", and Studio's own figures at full
> precision. Only redacted data, per-project settings honoured, home paths
> collapsed, no DSN, evidence roots or set paths, canaries in tests.

Working claim:
> specs/session-analytics-html-snapshot/{spec.md,plan.md,tasks.md} bind that
> as FR-001..FR-018. The differences from the issue are listed in plan.md
> and were approved by the owner on 2026-12-20.

Verdict: aligned
Confidence: high

Checked by re-reading issue #571, the export and its privacy floor, the API
routes and payload functions behind the four views, the MCP server's use of
OutboundPolicy, and the canary corpus and its coverage map.
