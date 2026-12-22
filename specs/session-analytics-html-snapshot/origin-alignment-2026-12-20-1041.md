# Origin alignment check — session-analytics-html-snapshot

Checked 2026-12-20, after the build, before its review.

Origin: issue #571, and the owner's approval of the spec on 2026-12-20.

Origin claim:
> One self-contained HTML file per Studio view (sessions, runs, routing,
> benchmark), with the data embedded as JSON, a banner with the export time
> and "snapshot, does not refresh", and Studio's own figures at full
> precision. Only redacted data, per-project settings honoured, home paths
> collapsed, no DSN, evidence roots or set paths, canaries in tests.

Working claim:
> The build matches FR-001..FR-018. The plan was corrected while building:
> the JSON is escaped text in a <pre>, the snapshot is not in the map of
> network senders, and the browser check uses real run ledgers and a test
> store, because the owner's store predates the schema.

Verdict: aligned
Confidence: high

Checked by re-reading issue #571 and the approved spec against the diff.
