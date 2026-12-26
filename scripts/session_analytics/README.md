# session_analytics

Copilot session analytics & process-mining pipeline (issue #63) — the
**Claude Code analyzer**, mirroring the architecture of the upstream
kiro-analyzer (which already covers Kiro). Ingests Claude Code (and Aider)
sessions into PostgreSQL + an embedded Kùzu knowledge graph, runs an
LLM-as-Judge heuristic pass over turns, exposes an MCP server, and serves a
Next.js Studio UI.

See `specs/session-analytics/{spec,plan,tasks}.md` for the full design.

## Quick start

```bash
# 1. First run: guided setup writes a repo-root .env (the SAME file the Studio
#    config page reads/writes). Press Enter to accept the zero-infra defaults
#    (local SQLite + local Ollama as judge — fully local).
./scripts/session-analytics setup

# 2. Ingest your local Claude Code sessions (nothing leaves the machine).
./scripts/session-analytics ingest

# 3. Inspect counts.
./scripts/session-analytics doctor
```

Configuration is a single repo-root `.env` (copy `.env.example`, run `setup`, or
edit it from the Studio **Settings** page — all three write the same file).
Prefer PostgreSQL over the default SQLite? Set `CCT_SA_DB` in `.env`:

```bash
docker compose -f scripts/session_analytics/docker-compose.yml up -d
# CCT_SA_DB=postgresql://cct:cct@localhost:5433/session_analytics
```

The zero-install path still works without `setup` — just pass `--db`:

```bash
./scripts/session-analytics ingest --copilot claude-code \
  --db "sqlite:////tmp/sa.db" --full
./scripts/session-analytics doctor --db "sqlite:////tmp/sa.db"
```

## Commands

| Command   | Purpose |
|-----------|---------|
| `setup`   | Guided first-run configuration → writes `.env`. |
| `start`   | One command: install dependencies, configure, ingest and open the Studio. |
| `list`    | List registered copilot adapters + judges. |
| `ingest`  | Parse sessions into the relational store (idempotent, incremental). |
| `doctor`  | Report store counts + source reachability (wizard status bar). |
| `graph`   | Build the Kùzu knowledge graph (M2). |
| `analyze` | LLM-as-Judge heuristic pass over un-labeled turns (M3). |
| `kpis`    | Compute session-level KPI rollups (M3). |
| `mcp`     | Run the MCP stdio server (M4). |
| `serve`   | Launch FastAPI + the Next.js Studio (M6). |
| `export`  | Export the relational store to CSV/Parquet (E7), or one Studio view to an HTML file (#571). |
| `watch`   | Loop incremental `ingest()` every `--interval` seconds until Ctrl+C (E6). |
| `correlate` | Link benchmark `run-record.json` session_ids to analytics sessions (E9). |
| `archive` | Archive full REDACTED trace text for opted-in projects (E10). |
| `search`  | Ranked full-text search over archived trace text (E10). |
| `embed`   | Compute session embeddings into a provenance envelope (E2 slice 1, #285). |
| `similar` | Populate `SIMILAR_TO` graph edges from stored embeddings (E2 slice 2, #287). |
| `clusters`| Group the stored `SIMILAR_TO` edges into clusters, read-only (E2 slice 3, #289). |
| `team`    | The team store's status and alerts (#174). |
| `runs`    | Auto-build runs from their ledgers, and the human verdict on each run's PR (#190 §12). |
| `gaps`    | Inter-turn gaps by the kind of turn that ends them, and active hours at several idle cutoffs, read-only (#422). |
| `labels`  | Judge validation: sample turns for human labels, import them, report agreement (#313). |
| `threads` | Rebuild session lineage from native identifiers (#371 A6). |
| `expectations` | Store what auto-build runs were required to achieve, and how it came out (#371 A5). |
| `evaluate` | Run the record contract's evaluators over stored records and runs and print their evaluations (#583). |
| `eventlog` | Write the stored records and runs as an OCEL 2.0 JSON event log (#583). |
| `calibrate` | Run the routing held-out evaluation and persist its report (#266). |

The Studio renders both read-only (E2 slice 4, #293) — see *Studio:
clusters view + similar panel* below.

`ingest` flags: `--copilot` (repeatable; default all), `--root`, `--db`,
`--developer-id`, `--redact {none,code,metadata-only}`, `--since <date>`
(only sessions modified on or after it), `--limit <n>` (the newest n),
`--session-id <id>` (repeatable), `--list` (print what would be loaded and
exit), `--incremental` (default) / `--full`.

Exit codes: `0` ok, `2` usage or an unknown command, `3` a runtime failure,
`8` not implemented. `doctor` exits `0` even when no store is configured or
the store cannot be opened; its JSON then carries the reason, as
`"store": {"error": "cannot open the store: …"}`.

## Record contract (agentic-records, #583)

Session Analytics reads and writes the record contract of
[`packages/agentic-records`](../../packages/agentic-records/README.md)
(eight rules; its version is `agentic_records.CONTRACT_VERSION`). **What moved:** an adapter now yields
an `AgentRecord` (one agent execution as ordered steps) instead of a
`RawSession`; the auto-build ledgers and the benchmark attempts are read as
`Run` records; the human verdict on a run, feedback, and the judge's results
are observations, feedback targets and evaluations of the contract. The
legacy adapters (Claude Code, Aider, Pi) keep working through
`agentic_records.compat`. Every API, CLI and MCP response keeps its keys.

### A store from before schema 15: recreate it

**Such a store must be recreated and re-ingested with
`session-analytics ingest --full`; there is no migration.** (A schema-15
store is not: schema 16 adds two tables to it in place, see *Completion-claim
labels* below.) A store from before schema 15 is refused with the remedy: delete the SQLite file (or drop the
Postgres schema), then run:

```bash
./scripts/session-analytics ingest --full
```

**What recreating loses.** `ingest --full` rebuilds sessions from their
transcripts and nothing else. Lost with the old store: human feedback and the
human labels, the verdicts on auto-build runs, the judge's labels and session
analyses, and any session whose source transcript is no longer on disk (it
cannot be ingested again). **Keep a copy of the store file first** (for
Postgres, dump the schema) if you need any of those.

### Sources and what they can show

```bash
./scripts/session-analytics list
```

prints every source with its contract version and twelve capabilities
(`human_turns`, `prompt`, `tool_input`, `tool_output`, `tool_exit_status`,
`tool_duration`, `thinking`, `tokens`, `cost`, `timestamps`, `turn_identity`,
`delegation`). `true` and `false` are facts the source establishes; **`null`
means unknown**, and an evaluator that needs a capability that is not `true`
reports `not_measurable` rather than a number (rule 2). Lineage detection runs
only for sources whose `turn_identity` is `true`.

The built-in sources are `claude-code`, `aider`, `pi`, `auto-build`,
`benchmark` (the last two yield runs and are driven by `expectations` and
`correlate`) and `kiro-stream-json`. A source shipped by another package
registers through an `agentic_records.sources` entry point; see the package
README, including its warning that entry points load third-party code.

**The Studio rule.** A record's steps become the turns the Studio shows:
`prompt` and `human_input` steps are user turns, `message` steps assistant
turns; a `tool_call` attaches to the current assistant turn or opens one with
empty text; a `tool_result` fills its call. `thought`, `delegation`,
`permission`, `usage`, `lifecycle` and `error` steps are stored in the
`agent_step` table only, not shown and not counted. A tool result whose source
reported no outcome is stored with `is_error` NULL (not an error, not a
success) and served as `is_error: null`.

### Redaction and the stored capabilities

Every step is redacted under the session's mode before the first write
(rule 7), and the capabilities stored for the record are recomputed after
redaction: under `code`, `tool_input` and `tool_output` are stored `false`;
under `metadata-only`, `prompt` and `thinking` as well. Under
`metadata-only` a step's native `status` string is also stored as a redaction
marker, so native statuses cannot be read from steps in that mode.

### Evaluate

```bash
./scripts/session-analytics evaluate --out evaluations.jsonl
./scripts/session-analytics evaluate --session 1
./scripts/session-analytics evaluate --run <run key>
```

Runs the three built-in evaluators (`headless.trajectory`,
`headless.efficiency`, `run.expectations`) over the stored records and runs,
stores each evaluation, and writes it as one JSON object per line to `--out`
(default stdout; the count goes to stderr). An existing `--out` file is
replaced only once the new one is complete. `--session` takes a stored
session's numeric id, `--run` a stored run's key.

Evaluators read what is stored, after redaction. **Under the default `code`
redaction `headless.trajectory` is `not_measurable`**: it requires
`tool_input`, which `code` removes (rules 2 and 7 working as designed). It
measures only a session ingested with `--redact none` while the configured
mode (`redaction_mode`, `CCT_SA_REDACTION`) is also `none`: a store is never
read looser than its configuration. `headless.efficiency` needs only
timestamps and still measures.

### Event log

```bash
./scripts/session-analytics eventlog --out events.json
./scripts/session-analytics eventlog --out agent-events.json --process agent
```

Projects every stored record and run through the default projector and writes
an OCEL 2.0 JSON document (`objectTypes`, `eventTypes`, `objects`, `events`).
`--process` keeps one process of the activity vocabulary (`agent` or `run`).
An event without a timestamp is left out of the file (rule 3). Without
`--process` the sink counts them: the summary's `events_without_time` and the
`eventlog:` line report how many were left out. With `--process`, the process
selection removes the events without a timestamp before the sink sees them, so
the summary then reports 0 left out. Sessions of a project configured `ingest: off` are left
out.

**What the file carries:** event, object and record ids, activity names, times,
and a few status attributes (the canonical tool name, `is_error`,
`exit_status`, the source's native status). **What it does not carry:** step
text, tool input, tool output or an observation's value. A benchmark run's key
is its attempt directory's absolute path, as in the existing export, so the
file names that path.

### The `kiro-stream-json` source

Reads the event files `kiro-cli chat --no-interactive --output-format
stream-json` writes. They go to a file of your choosing and have no standard
location, so the source reads **only a configured root**, and the default is
none:

```bash
CCT_SA_SOURCE_KIRO_STREAM_JSON=/path/to/events ./scripts/session-analytics ingest --copilot kiro-stream-json
./scripts/session-analytics ingest --copilot kiro-stream-json --root /path/to/events
```

or set `sources."kiro-stream-json"` in `session-analytics.json`. Every
`*.jsonl` file under the root whose first object is `runStarted` is one stream;
files of one session are loaded together. Cost is stored in the unit Kiro
reports (credits), never converted; Kiro's events carry a time only on the turn
start and end, so only those two steps have one. A line that is not a JSON
object is skipped and counted (`kiro.skipped_lines`), as is an event this
version does not know (`kiro.unrecognized_events`).

A Kiro session names its project only in a permission prompt (the workspace
root, recorded as `kiro.project_from`); one with no prompt has none, and any
native session with no project is treated as the strictest project. It is
stored under the strictest redaction mode among the global mode and every
project override, unless you pass `--redact`, which replaces that mode (the
CLI wins over a project's mode, as it does for a known project). It is not
stored at all, and is counted as `sessions_unplaced_withheld` in the ingest
summary, when any project is configured `ingest: off`; `--redact none` does not
change that. The same rule applies when a stored session of that kind is read
out: `evaluate`, `eventlog`, export and the other outbound surfaces skip it when
any project is `ingest: off` since it was stored, and treat its current mode as
the strictest configured one. A file holding several sessions is gated per
session (ingest and `archive` alike), so a session appended to it is picked up
by the next incremental run (the sessions already in that file are re-read with
it).

**This source rests on ONE recorded capture** of `kiro-cli 3.8.1`. It may
need a second pass against other versions' event files, or against files from
CI jobs, before it is relied on beyond that format.

## Judge (LLM-as-Judge)

By default the judge is **local Ollama** (model `llama3`) — fully local, so no
session content leaves the machine. It is fully pluggable; opt into a cloud
judge in `.env` / the Settings page / per-run:

```bash
./scripts/session-analytics analyze                              # default: local Ollama (llama3)
./scripts/session-analytics analyze --judge ollama:qwen3         # another local model
./scripts/session-analytics analyze --judge claude-code:         # Anthropic via the claude CLI (opt-in)
./scripts/session-analytics analyze --judge openai:my-model      # LM Studio / vLLM / OpenAI / Azure
#   (set CCT_SA_JUDGE_BASE_URL, e.g. http://localhost:1234/v1, + CCT_SA_JUDGE_API_KEY)
```

With no `--judge`, every copilot's turns go to the local Ollama judge.

## Privacy

Ingestion is fully local and the API binds `127.0.0.1`. `--redact code` (the
default) strips fenced code blocks and tool inputs/outputs to length+hash before
any DB write **or judge prompt**; `--redact metadata-only` stores no content at
all. The default judge is local Ollama, so nothing leaves the machine. Opting
into the `claude-code` judge (explicitly, via `--judge` or `.env`) sends those
*redacted* previews to Anthropic via your local `claude` CLI; a localhost
OpenAI-compatible endpoint keeps the pipeline fully local.

## Configuration

Defaults live in `config_data/defaults.json` (JSON, stdlib — the unit suite
needs no third-party deps). Override per-user via `session-analytics.json` in
the harness home, `${CCT_HOME:-~/.cct}` ([what lives there](../../docs/cct-home.md)),
per-env via `CCT_SA_*` env vars, or per-invocation via CLI flags. This page
writes `~/.cct/…` for that home; with `CCT_HOME` set, read it as that
directory. The
tool-name and file-language normalization maps are data files in `config_data/`,
not hardcoded in source.

### Per-project privacy granularity (E8, issue #84)

The global `redaction_mode` applies to every project by default. To set a
stricter (or looser) redaction for specific projects, or to fully exclude a
project from ingestion, add a `projects` block to `config_data/defaults.json`
(or your `~/.cct/session-analytics.json` override):

```json
"projects": {
  "sensitive-client-a": { "redaction_mode": "metadata-only" },
  "internal-experiments": { "ingest": "off" }
},
"project_ids": [
  { "match": "/Users/dev/work/client-a", "id": "sensitive-client-a" }
]
```

- **Project keys**: a session's settings are looked up under two keys, both
  resolved from its captured `cwd`: (1) the `id` of the first matching
  `project_ids` rule (`match` is a substring of the `cwd`, e.g.
  `/Users/dev/work/client-a` matches any subdirectory of that repo); (2) the
  **git repo root** when that `cwd` is a local git worktree
  (`git -C <cwd> rev-parse --show-toplevel`), as an absolute path; a path
  key matches however it is spelled (`C:/repo` or backslashes, a trailing
  separator, a symlink, an 8.3 short name, letter case on Windows). A
  `projects` entry under either key applies (#477), so an entry keyed by an
  id holds for a checked-out repo, and an entry keyed by a repo's path holds
  inside a rule broad enough to cover it. With no entry under either key
  there is no per-project override and the global default applies. A key is
  **never the raw cwd itself** — only a configured id or a detected repo
  root — so subdirectories/worktrees of one repo share a single setting
  instead of fragmenting. Without a rule, key the `projects` entry by the
  repo's absolute path.
- **An entry under both keys: the stricter setting holds.** The session is
  opted out if either entry says `ingest: "off"`. Otherwise its
  `redaction_mode` is the stricter of the modes the two entries state, or
  the global mode when neither states one. It is archived only if both
  entries set `trace_archive: true`. This is the lookup everywhere a
  project's setting is read: ingest, everything sent off the machine, the
  trace archive and the heartbeat sweep.
- **Redaction precedence** (per session): explicit CLI `--redact` (if passed)
  > the project's `redaction_mode` > the global default. The resolved mode
  is what's actually applied before any DB write or judge prompt, and is
  recorded in `copilot_session.redaction_mode`.
- **`ingest: "off"`** is a hard privacy boundary: that project's sessions are
  skipped entirely — no DB rows, no judge calls, not even incremental
  bookkeeping. An explicit `--redact` on the CLI does **not** force-include
  an opted-out project. Skipped sessions are counted per project and
  reported in the `ingest` summary (`sessions_opted_out`,
  `per_project_opt_out`).
- **Changing a project's privacy applies to what leaves the machine at once
  (#457).** Everything sent off the machine — the per-turn judge, session
  analysis, Ask, embeddings and MCP — reads the stored text under the
  stricter of the mode it was ingested with and the project's *current*
  mode. A project tightened after ingest sends a `metadata-only` marker in
  place of each stored text (never a re-redaction of the stored, already
  truncated preview), and a project now set to `ingest: "off"` sends
  nothing at all: no text, marker, row or id, and no list or breakdown
  names it; store-wide totals may still count it. The store itself is not
  rewritten: re-ingest with `ingest --full` to rewrite previews, and use a
  new, empty store to drop an opted-out project's stored sessions.
- **Key opted-out projects with a `project_ids` rule.** The floor resolves
  each session's project when text leaves the machine, not only at ingest.
  A key found by git-root detection needs the repository to still be on
  disk at that path; if it has moved or been deleted, the session falls back
  to the global mode and its project's opt-out no longer applies. A
  `project_ids` rule matches the recorded path itself, so an entry keyed by
  its id keeps applying either way.
- **No `projects` block configured** (the default): every session ingests
  with the global `redaction_mode`, exactly as before this feature existed —
  fully additive, no migration required.
- The Studio **Settings** page's "Recorded per-project redaction" card
  shows the mode each project's stored sessions were **recorded** under
  (read-only, from `copilot_session.redaction_mode` grouped by project). It
  is not the current configuration: what leaves the machine uses the
  stricter of the recorded mode and the project's current one, as above.
  The card does not edit per-project config; that lives in the layered
  config file above.
- **Request admission (#103).** The API validates the `Host` header against
  an allowlist (`127.0.0.1`, `localhost`) on every route, rejecting anything
  else with `400`. This is what stops **DNS rebinding** — a hostile page that
  re-resolves its own name to `127.0.0.1` reaches the API *same-origin*, so
  CORS never applies, and loopback binding does not help because the browser
  is a co-resident client. A browser always sets `Host` from the URL, so page
  script cannot forge it. State-changing requests (everything except
  `GET`/`HEAD`) additionally require that any `Origin` header present is one
  of the Studio's; an **absent** `Origin` is allowed, because non-browser
  callers (curl, scripts, tests) never send one — which also means this
  second layer does not constrain a local non-browser process, and is not
  meant to. To reach the API from another host, extend `API_ALLOWED_HOSTS`
  in `constants.py` deliberately. Note: IPv6 literal hosts cannot be
  allowlisted (the middleware splits on `:`); irrelevant while the server
  binds IPv4 loopback.
- **Test Connection** reports a *category*, never the driver's own message
  (#100): authentication failed / host unreachable / database missing /
  driver not installed / malformed DSN / permission denied / unknown, each
  with a fixed explanation and a stable `error_code`. Driver messages carry
  hostnames, IPs, ports and usernames, and this endpoint accepts a
  caller-supplied DSN, so the detail goes to the **server log** — check
  there when the category is not enough.
- **Test Connection only attempts DSNs it is allowed to attempt (#101).**
  The DSN is screened *before* any connection, so the endpoint is neither a
  port scanner nor a file creator:
  - **Scheme** must be `sqlite`, `postgresql` or `postgres` — anything else
    is `scheme_not_allowed`. Compared case-insensitively, so `SQLITE://`
    gets the SQLite rules rather than slipping past them.
  - **Host** must be loopback (`localhost`, `127.0.0.1`, `::1`) or the host
    of a DSN you have configured — both the **saved** config and the one
    the server was started with count, so testing works in either order
    (edit-then-test, and save-then-test without a restart). Anything else
    is `host_not_allowed`. A hostless DSN (unix-socket Postgres) is local
    by nature and passes.
  - **SQLite** must name a file that already **exists**, or be in-memory
    (`sqlite://`). Probing a fresh path used to *create* a schema file
    wherever the caller pointed; now it returns `sqlite_file_missing` —
    save the config and run `ingest` to bring the database into being.
    The probe opens SQLite with `sqlite_mode="rw"`, which **refuses** to
    create, so the rule is enforced at the open and not merely pre-checked.
    Ingest, setup and the tests use the default mode and still auto-create.
  - A DSN whose host cannot be **parsed** is refused, not assumed local.
    Loopback is recognized in any notation (`127.0.0.2`, expanded `::1`),
    not just the canonical spellings.
  - The host is checked against the target the **database driver** will
    actually dial, not just the URL authority. libpq reads a connection
    URI's query string as connection keywords, so `?host=`, `?hostaddr=`
    and `?service=` can redirect the connection out from under a
    localhost-looking authority. Where psycopg is installed the effective
    host is read from libpq's own parser (so the allowlist checks exactly
    what libpq connects to); where it is not, those redirecting keywords are
    refused outright, and a URL `#fragment` or a malformed `host:port` is
    rejected too. Defense-in-depth on top of #103's browser block.

## Developer identity + local heartbeat (B1, issue #187)

Sessions are stamped with a derived `developer_id` instead of the `"local"`
stub. Precedence: `--developer-id` flag (taken **verbatim** — pre-B1 stamps
like `Team_A` stay joinable) > `CCT_DEVELOPER_ID` (real env > repo `.env`)
> the `developer_id` config key > the local-part of `git config --global
user.email` (machine identity — deliberately not the launch directory's
repo-local email) > `"local"`. Derived sources are kebab-normalized; the
`developer` table is populated on every ingest, committed even when the run
ingests nothing. Identity is **derived attribution, not authentication**
(the epic's identity/auth decision is a later slice). Note: an incremental
run never touches existing rows, but an explicit `--full` re-ingest
rebuilds each session row and therefore re-stamps it with the
currently-derived id.

**Privacy note:** the derived id (typically a name-derived email
local-part) now flows into CSV/Parquet exports, Kuzu graph nodes, MCP
query results, and the dashboard — artifacts that previously said `local`.
Use `--developer-id`/`CCT_DEVELOPER_ID` with an opaque value if you share
those artifacts.

Pi sessions also emit a local heartbeat (`.cct/heartbeat.json`, written at
checkpoint time) which ingest/`watch` picks up into the `local_heartbeat`
table — **last-seen** in-flight state (`last_heartbeat_at` proves "a CCT
action happened at T", never that a session is alive now; alerting is a
later slice; a project whose directory disappears keeps its last-seen row).
Heartbeat discovery covers the scan root, store-known pi projects, and the
process's own cwd when it carries `.cct/` — so `--root` scopes sessions,
not heartbeats. The per-project `ingest = "off"` opt-out applies to
heartbeats in full (nothing is written for an opted-out project).
Everything is local-first: no service, no remote write.

## Cost tracking (E5, issue #83)

`ingest` computes each turn's `cost_usd` from a price table, so cost is never
guessed or hardcoded in source.

**The price table** lives in the `pricing.models` block of
`config_data/defaults.json` (or your `~/.cct/session-analytics.json`
override), keyed by model id:

```json
"pricing": {
  "models": {
    "claude-opus-4-8": {
      "currency": "USD",
      "effective_date": "2026-05-01",
      "input": 15.0,
      "output": 75.0,
      "cache_read": 1.5,
      "cache_write": 18.75
    }
  }
}
```

- Rates are **USD per 1,000,000 tokens** (`input`, `output`, `cache_read`,
  `cache_write` — the four token types Claude Code reports).
- **`effective_date`** is also the *price version*: it is stamped onto every
  turn priced with that rate (`copilot_turn.cost_price_version`), so a stored
  `cost_usd` is always traceable to the rate that produced it.
- **`currency`** must be the same across every entry in the table — a table
  mixing currencies (no normalization is performed) is **rejected at load**
  with a `ValueError`.
- **Updating rates**: edit the entry (or add a new model) and re-ingest.
  Changing a rate does **not** re-price already-ingested turns — their
  `cost_usd`/`cost_price_version` reflect whatever was effective when they
  were ingested (v1 has no bulk re-price pass; see
  `specs/session-analytics-cost-tracking/plan.md`, D-repricing).
- **Unknown models**: a turn whose model has no entry in the table gets
  `cost_usd = NULL` (never silently `0`) and is tallied + logged once at the
  end of `ingest` (`unpriced_models` in the ingest summary / CLI output).
- **No `pricing` block at all**: `cost_usd` stays `NULL` for every turn —
  identical to pre-E5 behavior (fully additive, no migration required to
  keep working).
- **Per-turn model attribution**: `copilot_turn.model` is captured per
  assistant message (falling back to the session's `copilot_session.model`
  when a message doesn't report its own), so a mid-session `/model` switch
  is priced correctly per turn.

**Rollups**: session cost = Σ its turns' `cost_usd` (a query, not a stored
column); the dashboard reports total cost + cost-per-session, and
cost-per-outcome (cost grouped by session `phase` and by judge
`sentiment`/heuristic label) via `/api/dashboard/cost`.

## Export (E7, issue #87)

`export` writes the relational store to CSV (always available, stdlib) or
Parquet (optional `pyarrow`) for spreadsheets, pandas, or DuckDB:

```bash
# One-row-per-session summary → stdout (the default table + format).
./scripts/session-analytics export --format csv --table sessions

# A single table to a file.
./scripts/session-analytics export --table turns --out turns.csv

# One file per table, written into a directory.
./scripts/session-analytics export --table all --out ./export/

# Parquet (needs `pip install pyarrow`) always writes to a file.
./scripts/session-analytics export --format parquet --table sessions --out sessions.parquet

# The store as it is, without applying the projects' current settings.
./scripts/session-analytics export --table all --raw --out ./export-raw/
```

**Tables** (fixed, documented column order — see `export.py`):

| Table      | Contents |
|------------|----------|
| `sessions` | One denormalized row per session: identity/timing columns, the E5 cost rollup (`cost_usd`, Σ its turns'), the E8 `redaction_mode`, and the `session_kpi` columns (prefixed `kpi_`, `NULL` when the session has no labeled turns). **Default table.** |
| `turns`    | One row per turn: sequence, role, token/cost columns, the parent session's `redaction_mode`, and the stored `content_preview`. |
| `labels`   | One row per `heuristic_label` (the judge's per-turn labels). |
| `kpis`     | One row per `session_kpi` (the session-level rollup a rubric produced). |
| `benchmark_results` | One row per benchmark attempt outcome (E9): stable identity + result + `session_ref`. |
| `trace_documents` | One row per archived trace turn (E10). **⚠ Contains FULL redacted turn text**, not 500-char previews — a materially wider disclosure than the preview tables. Only opted-in projects have rows, and every row passed redaction, but review before sharing an export that includes it. |
| `feedback` | One row per feedback record (#371 A3), current and superseded, anchored by `session_ref` + sequence numbers. **Carries a person's own words** (`value_text`, `rationale`), which are not redacted. |
| `all`      | One file per table above, written as `<table>.<format>` into `--out <dir>`. **Note:** since E10 this includes `trace_documents` — if your workflow shares `--table all` output, be aware it now carries full redacted trace text for opted-in projects. |

**Formats**: `--format csv` (default, stdlib `csv`, streamed row-by-row — the
full table is never loaded into memory) or `--format parquet` (`pyarrow`,
same columns + ordering as CSV; the table is built in memory once before
writing). A missing `pyarrow` prints an install hint to stderr and exits with
the usage code (never a traceback):

```
error: Parquet export needs the 'pyarrow' package (pip install pyarrow): ...
```

**Output semantics**: a single CSV table defaults to stdout, or `--out
<file>` to write one; Parquet is binary and always requires `--out`; `--table
all` always requires `--out <dir>`.

**Redaction-safe by construction (FR-6)**: export reads ONLY the relational
store — it never re-reads raw transcripts, so it can only ever surface what
`ingest` already wrote. A project opted out under E8 (`ingest: "off"`) before
its sessions were ingested has no rows in the store.

**Your current project settings apply (#487)**: by default `export` applies
each project's current settings, as every path that sends session text off
the machine does, reading them under both of the project's keys (its
`project_ids` id and its git root):

- A project opted out since ingest has no row in `sessions`, `turns`,
  `labels`, `kpis`, `trace_documents` or `feedback`. A `benchmark_results`
  row linked to one of its sessions keeps its outcome with `session_ref`
  empty. A `run_dir`, or a session's `benchmark_run_dir`, under the
  project's path is emptied.
- A project tightened since ingest exports its sessions' stored text
  (`turns.content_preview`, `trace_documents.content`) as a metadata-only
  marker, and their `redaction_mode` reads `metadata-only`. Feedback text,
  which no mode governs, is exported as stored. An archived turn is judged
  by the mode it was archived under, so it stays a marker after
  `ingest --full` until `archive --full` rewrites it.

When that changes anything, `export` prints one line on stderr for each table
it changed, in counts only and never naming a project, for example:

```
export: turns: 7 rows dropped (project opted out)
```

`--raw` writes the store as it is and prints one stderr line giving how many
sessions of opted-out and of tightened projects it wrote as stored. Neither
rewrites the store: to remove an opted-out project's rows for good, use a
new, empty store. `redaction_mode` is an exported column on `sessions`,
`turns` and `trace_documents`, so an export self-documents its own privacy
posture per row (a `redaction: none` session exports its raw preview — the
operator's own ingest-time choice).


### One view as an HTML page (#571)

`export --format html --view sessions|runs|routing|benchmark` writes one
self-contained page, to `--out` (readable by you only) or stdout. `--id`
narrows it to one session, run or evidence set, and `--limit` bounds the
sessions list. `--table` and `--raw` do not go with it.

- **What can be in it** is the field lists in `snapshot/views.py`. A field a
  payload gains later stays out until it is listed there, and a listed field
  that disappears fails the export.
- **No script and no request**: the page is rendered when it is exported, its
  policy is `default-src 'none'`, and its data is in it a second time as JSON
  at full precision.
- **Session text** is left out. `--with-text`, with `--view sessions --id`,
  adds the stored previews under the project's current redaction mode.
- **Never in it**: error messages, an error's first line, tool inputs and
  outputs, archived text, feedback, analyses, developer ids, the DSN and the
  configured roots. Every string also passes the scrub routing evidence is
  published through.
- **Opted-out projects** are left out of lists and totals. A benchmark attempt
  linked to one is still counted, as in the CSV export; its session's cost and
  duration are not.

## Watch (E6, issue #89)

`watch` keeps the store fresh without a cron job or manual re-runs: it loops
incremental `ingest()` — the same config-resolved redaction/projects/pricing
as `ingest` — on an interval, until you stop it:

```bash
./scripts/session-analytics watch --interval 15
./scripts/session-analytics watch --interval 15 --db "sqlite:////tmp/sa.db" --copilots claude-code
```

- `--interval` (default `15` seconds, minimum `1`) — time between cycles.
- `--db` — same DSN resolution as every other command (else config /
  `CCT_SA_DB`).
- `--copilots` — repeatable copilot id to watch (default: all registered).

Each cycle is **incremental** (never `--full` — new/changed sessions only,
via the same mtime-gated `should_ingest` check `ingest` already uses) and
logs its `IngestStats` summary (ingested / skipped / opted-out counts) so an
operator can see per-cycle progress.

**Fail-fast setup, resilient runtime**: the **first** cycle surfaces
setup/config errors (unreachable DB, bad schema) as a non-zero exit — no point
looping on a broken config. Once the watch is running, a transient error in a
later cycle (e.g. a momentarily unreachable source) is logged and does **not**
stop it — it retries on the next cycle.

**Interruptible**: Ctrl+C (SIGINT) or SIGTERM stop the loop cleanly between
cycles — no traceback, exit code `0`.

**Studio auto-refresh**: while `watch` is running, the Studio dashboard and
sessions list auto-refresh (poll every ~15s) so new data shows up without a
manual reload; a small "auto-refreshing (every Ns)" indicator marks this.

**Deferred (out of scope for this slice)**: this is a polling loop, not a
push mechanism — there is no native filesystem watcher (fswatch/inotify) and
no WebSocket/SSE push to the Studio. A later E6 issue may add push-based
updates; for now, `--interval` controls the responsiveness/cost trade-off.

## Correlate (E9, issue #91)

`correlate` links benchmark run artifacts to the analytics sessions they
produced, so a session can be traced back to its benchmark attempt directory:

```bash
./scripts/session-analytics correlate --runs-root benchmarks/runs
./scripts/session-analytics correlate --runs-root benchmarks/runs --db "sqlite:////tmp/sa.db"
```

It recursively scans `--runs-root` for `run-record.json` files and, for each
record that carries a Claude Code `session_id`
(`backend.metadata.session_id`), stamps `copilot_session.benchmark_run_dir`
with that record's **attempt directory** on the matching
`(copilot='claude-code', session_id)` row (a parameterized, idempotent
UPDATE). No schema change — the column already ships in the DDL.

**Exact `session_id` join only, scoped to the claude-code backend.** Matching
is a strict equi-join on the session UUID that both the benchmark harness and
the analytics ingest capture from the same source. A record whose
`backend_id` names another backend (aider/codex/stub) is counted
`out_of_scope` — never miscounted as an unmatched claude-code session. Runs
whose `session_id` is null (bare mode, timeouts) or whose id matches no
ingested session are **not** linked — they are reported, not fuzzy-matched.
Stamped paths are `resolve()`d, so relative and absolute `--runs-root`
spellings stamp the identical value (idempotent re-runs).

**Coverage is explicit.** The command prints a summary that breaks out every
counter — `scanned`, `out_of_scope`, `with_session_id`, `linked`, `unmatched`
(session id present but no session row), `null_session_id`, and
`duplicate_session_id` (2nd+ record carrying the same id; still linked,
last-writer-wins) — so gaps are visible, never hidden:

```json
{ "scanned": 42, "out_of_scope": 6, "with_session_id": 24, "null_session_id": 12,
  "linked": 22, "unmatched": 2, "duplicate_session_id": 0 }
```

The linkage also surfaces in the sessions export (a `benchmark_run_dir` column,
NULL for organic sessions) and in a backend dashboard summary
(`GET /api/dashboard/benchmark`: linked vs unlinked sessions +
`distinct_benchmark_attempts` — named for what the column stores, per-attempt
directories, not runs).

### Outcomes (E9 outcome slice, issue #92)

`correlate` also ingests each attempt's `score.json` into a **`benchmark_result`**
table — one row per attempt directory (`UNIQUE(run_dir)`, idempotent re-runs)
carrying the **stable identity** (`benchmark_id`, `task_id`, `backend_id`,
`run_id`, `attempt` — chosen precisely because attempt *paths* get archived or
pruned, while the identity survives), the outcome (`result` ∈
pass/fail/error/timeout, `tests_passed`/`lint_passed`/`typecheck_passed`,
`elapsed_seconds`, diff stats), and a nullable `session_ref` to the linked
analytics session. Outcomes are stored for **every** backend (the table is
analytical record); only session *linking* stays claude-code-scoped. It's a
new table on purpose: `apply_ddl` re-runs `CREATE TABLE IF NOT EXISTS` on
every command, so a current store picks it up with no migration. The
attempts are also stored as runs (#583); a store from before schema 15 is
recreated, see *Record contract* above.

**Missing vs malformed** (strictness rule): a missing `score.json`, or missing
keys inside one, are tolerated — absent fields become NULL and the row is
still stored. But a present field with a **malformed type** that would corrupt
aggregates (a `result` outside the enum, a string where a number belongs,
`0/1` where a real boolean belongs) rejects the whole score: it is counted in
`scores_missing`, logged, and never coerced. The summary gains three counters —
`scores_ingested`, `scores_missing`, and `skipped_run_records` (attempt dirs
whose `run-record.json` itself was unreadable/malformed — dropped, but
visibly) — alongside the link counters.

**Transactions**: `correlate` commits **once per scan** (not per record). If a
scan fails mid-run, the partial counters gathered so far are printed to
stderr (same JSON shape) before the non-zero exit — explicitly labeled
**processed-only**: the transaction rolled back, so none of that run's rows or
links were persisted; re-run after fixing the error.

**Comparison**: `GET /api/dashboard/benchmark` additionally returns
`by_result` — per result: `attempts`, `linked_sessions`, `total_cost_usd`
(summed from **linked** sessions' turn costs only; unlinked attempts count in
`attempts` but contribute no cost), and `avg_duration_seconds`. The raw table
exports via `--table benchmark_results` (and `--table all`).

**Deferred (out of scope)**: a Studio comparison UI; a fuzzy `project_path` +
time-window fallback for null-`session_id` runs — a later E9 issue.

## Harness stamp (#371 A4a)

Every Claude Code session ingested after the stamp is installed carries
the harness it ran under, so "did the new skill change anything" has a
population to compare over (the compare itself is A4b):

| Fact | Where it comes from |
|---|---|
| `cct_version`, `cct_sha` | `~/.cct/harness.json`, written by `setup.sh` on install and `--sync`: the repo's `package.json` version and the **full** commit the instructions were installed from |
| `instructions_digest` | sha256 over the rules, skills, agents and commands actually present in `~/.claude` at session start — hand edits included |
| `providers_digest` | sha256 of the providers profile's bytes at session start (the bytes are read only to hash them) |
| `cli_version` | the Claude Code CLI version the transcript records carry |
| `harness_mixed` | true when a later stamp for the same session, or a second CLI version in its transcript, differed from the earliest |

The first four are captured **when the session starts**, not at ingest,
by the `SessionStart` hook `harness-stamp.sh` (installed by `setup.sh`
beside the other hooks), which appends one JSON line per session start
to `harness-stamps.jsonl` in the harness home, `~/.cct/` unless `CCT_HOME`
is set (`CCT_HARNESS_STAMPS` moves the file for the hook and the reader
alike). The variable is read from the process
environment only, never from `.env` (the hook cannot see that file), and
must be an absolute path the hook and the reader open as the same file:
`/home/you/ledger.jsonl`, or on Windows `C:/Users/you/ledger.jsonl`
(`~`, a relative path and a drive-less `/tmp/...` mean different
folders to Bash and to Python, so the reader refuses them and says so).
Ingest joins that ledger by session id and
writes the columns on `copilot_session`. Capturing at ingest would stamp
every `--full` re-ingest of an old transcript with today's instructions;
capturing at session start cannot.

**Earliest wins, and a difference is a fact.** A resumed session may
span a `--sync`; its stamp is the earliest valid ledger line, and a
later line that differs marks it `harness_mixed` rather than moving its
earlier turns to the newer harness. Identical lines from a resume or
compaction are not a difference. A stamp, once stored, is sticky: a
re-ingest that finds no ledger line (a pruned ledger, or
`CCT_HARNESS_STAMPS` pointing elsewhere) keeps the facts already
recorded, and mixed stays mixed. The session page shows the stamp
(digests and sha shortened, full on hover), "mixed — earliest stamp
shown", or "Harness: unstamped".

**What is unstamped, and stays so.** Sessions from before the hook was
installed; Pi and Aider sessions (no hook); plugin-only Claude Code
sessions — the generated plugin deliberately omits the hook, because a
plugin loads its instructions from `CLAUDE_PLUGIN_ROOT`, not `~/.claude`,
and a digest of the wrong tree would be worse than none. The ledger is
untrusted local input: every field is bounded and shape-checked on read,
a malformed line is skipped with one warning, a missing ledger is a
no-op.

**Schema 10, and stores from before it.** Six columns on
`copilot_session`; the DDL cannot add them in place, so a pre-10 store
is refused at startup with the same remedy as schema 8 (recreate, then
`ingest --full`). Only sessions that ran after the hook was installed
will carry a stamp after the rebuild.

## Expectations (#371 A5)

What an unattended auto-build run was **required** to achieve, and how
it came out — so success is declared rather than inferred.

The declaration already exists: a run is admitted only after
`validate-spec.sh --unattended` proves every `FR-N` in
`specs/<feature>/spec.md` maps to an executable verifier, and the driver
freezes each requirement's `statement_sha` into the ledger. A5 stores
that pair so it **outlives the ledger directory**, which is archived and
pruned — the same reason the verdict observation outlives it.

```bash
# Read every ledger under a .cct root (live and archive) into the store.
./scripts/session-analytics expectations
./scripts/session-analytics expectations --ledger-root /path/to/.cct --project-dir /path/to/repo
```

A separate pass, not part of ingest: a ledger is completed at the
landing gate, long after the transcripts it refers to were ingested.
It is idempotent, and it writes **nothing** for a run whose identity it
cannot establish — no `attempt_id`, no frozen contract, or no `init`
event — reporting each skip with its reason.

**The requirement text is recovered, or recorded as unavailable.** The
frozen contract carries `statement_sha` but no text. The pass reads
`spec.md` at the run's `branch_base_ref`, re-extracts with the same
`vc_extract_frs` admission used, and accepts a statement **only when
its recomputed hash equals the frozen one**. Otherwise `statement` is
NULL with `statement_source = unavailable` — today's working-tree text
is never substituted, because presenting a later edit as what was
admitted is exactly the history-rewriting admission exists to prevent.

**Three states, and a fourth that is the absence of rows:**

| State | Meaning |
|---|---|
| `met` | the verifier reported green, and it was not waived |
| `not_met` | a shape known to mean a real negative: deterministic `exit <nonzero>`, or a conformance/visual `fail` |
| `unknown` | the outcome establishes neither answer — **waived** (the driver writes those `green: true`, and waived means *not verified*), a bound that was hit, a run that could not be bounded, a visual `unreached`, a malformed detail, or **any wording this code has not seen** |
| *unevaluated* | no result row at all: **no recoverable consolidated result**. Not the same as "no verifier ran" — an unwaived visual `skip` aborts the gate before anything is written |

The fallback direction is deliberate and is the opposite of the obvious
one. The exit code is never stored, so the negative test reads prose; if
unrecognised wording became `not_met`, a reword in `auto-build-loop.sh`
would silently report requirements as **failed that were never judged**.
Falling back to `unknown` turns the same drift into visible missing
coverage. The driver's raw `green` and `detail` are stored beside the
normalized state so the derivation stays auditable.

**Identity.** A run is `(feature_id, attempt_id)`. `attempt_id` is the
driver's `$$-$RANDOM$RANDOM`, so two runs of one feature can share it —
and with an unchanged spec they share a contract digest too. A
`run_fingerprint` over the first `init` event, the base commit and the
contract digest tells them apart; a key match with a different
fingerprint is **reported and skipped**, never upserted over.

**Sessions associate through the run's agent slots** (`run_agent`), one
per session id the ledger recorded, keyed by the identity the ledger
gave (`copilot`, `session_id`) and with the phase in the slot's role
(`phase-<n>`). `session_ref` is not stored: it is resolved against the
stored sessions each time the run is read, so a transcript ingested
after the first scan is not lost — and coverage can tell "recorded but
not ingested" from "no session recorded".

**Stored as runs (#583).** `session-analytics expectations` reads the
ledgers through the auto-build `RecordSource` and stores each as a `Run`
(`run_key` `<feature_id>:<attempt_id>`): the requirements are the run's
expectations, each verifier result an observation named
`verifier.<kind>`, and the ledger's status, fingerprints and gate time
its attributes. A waived result is carried as the `waived` state and
`expectations.list_runs()` still reports it as `unknown` beside
`waived: true`.

**Read surfaces — one durable, one enrichment:**

- `GET /api/expectations?feature_id=&attempt_id=&limit=` and the MCP
  tool `list_expectations` read the **store alone**, so they keep
  answering after the ledger is pruned.
- The auto-build run detail (`GET /api/runs/{key}`) is **enriched**
  with the stored requirement text and states. It is *not* a
  post-pruning fallback: that route finds a run by scanning ledger
  directories, so it is unreachable once the directory is gone.

**Schema 11 added four tables, and schema 15 replaces them.** The
`expectation_run`, `expectation`, `expectation_result` and
`expectation_session` tables are no longer created; a store that has
them keeps them unread, and `session-analytics expectations` stores the
runs again in the run tables.

**Coverage is small and accrues forward.** As measured on 2026-09-25,
only 3 of 85 spec bundles carried a `verification.yaml`, and only a run
admitted under the unattended profile has a contract to freeze — those
counts move as the repository does. Expectations exist for
those runs and no others; manual sessions have no run identity and are
out of scope.

**Not delivered here:** a judge that *scores* against an expectation.
This slice records what was required and what happened; expectation-aware
judge scoring is an explicit successor.

### Comparing harness versions (#371 A4b)

The Dashboard's **Sessions by harness version** panel groups sessions by
one dimension of the stamp — instructions, CCT commit, CCT release, CLI
version or providers — and reports per group: sessions, median turns,
median tool calls, errors per 100 turns, priced cost with its coverage,
and from the packaged rubric the mean interaction quality, rework rate
and correction rate. Also `GET /api/dashboard/harness?by=<dimension>`
(an unknown dimension is a 400, never a column name from the caller) and
the MCP tool `compare_harness_versions`. The matching filter on the
sessions list takes one of four forms: `harness=<dimension>:<value>`,
`harness=mixed`, `harness=unstamped` or `harness=absent:<dimension>`.

Four kinds of row, and none is dropped or folded into another:

| Row | Meaning |
|---|---|
| a value | sessions that ran under exactly that value |
| `changed mid-session` | `harness_mixed`: the harness changed while the session ran, so it is evidence for neither version. **Checked first**, so a session whose earliest stamp happens to carry no facts is still mixed and not "unstamped" |
| `no <dimension> recorded` | stamped, but not on this dimension — a session carrying only the transcript's `cli_version`, grouped by `cct_sha` |
| `no harness stamp` | no fact at all: before the hook, plugin-only, Pi or Aider |

What it refuses to do, inherited from the per-developer rollup: it does
not rank (rows are ordered by value, named groups last — a table sorted
by "best" reads a harness change as a verdict it has not earned); it
does not report unknown cost as zero; and it does not hide the
degenerate cases — one version, or a dimension nothing records yet, is
explained in words instead of rendered as an empty-looking table.
**Every judge figure is null, not zero, when no session in the group
carries a label**, with `sessions_judged` as the denominator. The two
**rates are weighted by labelled turns**, not averaged per session: one
rework turn beside ninety-nine clean ones reads 0.01, not 0.50.
Interaction quality is the mean of the per-session means, because a
session is one reading of how the work went.

A row reports its group *kind* separately from the dimension's value, so
a `cli_version` that literally reads "mixed" stays an ordinary value row
with its own link rather than merging into the named group.

Since #371 A5 each row also carries **Expectations**, attributed at
**run grain**: a run counts in a row only when every session it
discovered is linked *and* all of them fall in that row. The cell shows
the success rate (`met/evaluated`, or `—` when nothing was evaluated,
and `100%` only when every evaluated expectation was met) over the
evaluation coverage (`evaluated` out of every expectation those runs
carried) with what was not established beside it. Runs that belong to no
row — one spanning two harness versions, or one whose sessions could not
all be placed — are reported in a note **below** the table, never inside
a row.

Each row links to exactly its sessions through one closed filter on the
sessions list: `harness=<dimension>:<value>`, `harness=mixed`,
`harness=unstamped` or `harness=absent:<dimension>`. A value filter
excludes mixed sessions, and the filter bar offers only values that
return sessions.

These are observational groups, not an experiment: sessions differ in
what they were asked to do as well as in their harness. The panel is a
place to notice a difference worth investigating, not a proof of one.

## Feedback (#371 A3)

A session page takes feedback from a person on the session, on any turn,
and on any tool call in the trace tree: a **name**, a **value** of the type
the name takes, and an optional **rationale** ("why"). The names offered
are the packaged rubric's nine booleans (`rework_detected`,
`response_helpful`, …), `rating` (an integer 1–5) and `note` (free text);
a custom name (up to 80 characters) is accepted with any one of those
types. The server types the value by its name and refuses a mismatch
with a 400, so a `rating` of "good" or a `rework_detected` of `1` never
lands; text values and rationales are capped at 4,000 characters.

Feedback is history, not editing: "replace" writes a new row that names
the one it supersedes, and the old row stays. A row can be replaced once,
only by a row with the same name on the same target, and by anyone — a
person correcting a judge's row is the point. The page and the MCP
`get_session_details` tool show the **current** rows (`feedback` on the
session, each turn and each tool call); `GET /api/sessions/{id}/feedback`
lists every row with what superseded it. The source is never the
client's: a row written through the API is `human` from the developer id
the *server* resolves (`CCT_DEVELOPER_ID`, `.env`, config, git email, or
`local`), and a body that claims otherwise is ignored. Judge and code
sources write through the same `feedback.add_feedback` function and name
themselves; no judge writes feedback yet.

Targets are sequence numbers, not row ids, so feedback survives a
re-ingest of its session. Since schema 15 (#583) feedback can target any
record entity (a session, a step, a run), and a store from before schema 15
is recreated rather than migrated (see *Record contract* above), which drops
the feedback in it. `human_label`, the CSV path
and the judge-agreement statistic are untouched: feedback given here is
not counted in that statistic. **Feedback text is a person's own words
and is not redacted**; on a shared Postgres store the team sees it, and
the `feedback` export table carries it.

## Completion-claim labels (#649)

Two labels estimate how often an agent says the work is finished when it is
not, in interactive sessions. Both are on the user's turn:
`follows_completion_claim` (the previous turn is the agent saying so) and
`completion_claim_contradicted` (this turn says otherwise). The names are the
rubric file's `claim_labels`, a list apart from the nine of `bool_labels`: the
KPIs, the label filters, the exports and the feedback names cover the nine
only.

| Table | One row per | Written by |
|---|---|---|
| `heuristic_claim_label` | (`turn_id`, `rubric_name`) | the judge, with the turn's `heuristic_label` row, when the answer parsed; deleted with it on re-ingest |
| `human_claim_label` | (`session_ref`, `sequence_num`, `labeler`) | `labels import`; kept on re-ingest, like `human_label` |

`labels import` deletes a person's answers for a turn only when every label
cell of its row is blank, and never touches `human_claim_label` from a CSV
without the two columns.

`labels agreement` and `GET /api/judge/agreement` list the two after the nine
in `labels`, computed the same way, and add `completion_claims`: the judge
run's counts (`claims`, `decided`, `contradicted`), `min_pairs`, `rate`,
`reasons` and `line`. `rate` is null, with every reason, unless a judge run is
compared with a person, the run decided at least 20 claims, and each of the
two labels has at least 20 pairs and a defined kappa. `line` is the text
to print; do not compute a rate from the counts when `rate` is null.

**`turns_shared` can read lower than a claim label's `n`.** It counts turns
with a `heuristic_label` or `human_label` row from both sources. A person who
typed only the two labels for a turn has no `human_label` row for it, so the
turn is a pair for the two and is not in `turns_shared`. For the same reason
`labels runs`, and so the Judge quality card, does not list a labeler who
typed nothing but the two, and `--only-labelled-by human:<labeler>` does not
find their turns.

The judge's prompt has asked for the two since schema 16, under the unchanged
rubric name `heuristic-v1`. Use a named run (`analyze --rubric-name`) for any
comparison across that change. The procedure, its cost and the limits of the
estimate are in the
[cookbook](../../docs/session-analytics-cookbook.md), §7.1.

Schema 16 is additive: the two tables. They are created in place the next
time a schema-15 store is opened, and every existing row stays as it was. No
rebuild and no re-ingest. A turn labelled before then has no row in either
table and counts as not labelled.

## Search and filters (#371 A2)

The Sessions page filters by developer, model, tool (at least one call to
it), the packaged rubric's labels (marked true on at least one turn), tag,
a date range, and **priced cost**. The filters live in the URL, so a
filtered list can be linked. The dropdowns offer the values the store
really has, over the same population as the list, so "Show excluded (n)"
counts under the same filters. Two rules worth knowing: a "to" date names
the whole day, inclusive; and *priced cost* is the sum of the turns that
carry a price, so a session with no priced turn has an unknown cost and
matches neither bound, it is never shown as zero. The same filters are on
`GET /api/sessions` and the MCP `search_sessions` tool; an unknown tag or
label is a 400.

The **Search** page is ranked, deterministic matching over archived turns
(`GET /api/search`), with no model involved; every hit links to its turn
on the session page. It reports the archive's coverage alongside the hits,
so "no match" and "nothing archived yet" are told apart: only projects
that opted into `trace_archive` are searchable. **Ask** is the other
thing: it interprets the whole store through a model. Search takes a nav
entry that the #307 nav cut had left out, on purpose.

## Trace tree (#371 A1)

A session page shows, under each turn, what the agent did with its tools:
every tool call in order, the result that came back or a "no result
recorded" mark when the session ended mid-call, the files it touched, and
the time until the result. Subagent (sidechain) turns sit nested under the
turn that spawned them; one whose parent is not in the session stays at the
top level, marked. All of it is what ingest already stores, redacted then:
an input *preview*, never bodies. The same fields are on the MCP
`get_session_details` tool (`tool_calls`, `is_sidechain`, `parent_sequence`).

"Time until result" is the wall time from the turn that issued the call to
the transcript record that carried its result. Calls issued together in one
turn share a start, so their times overlap rather than add. It is `null`
when either timestamp is missing or malformed, or the clock went backwards,
the same rule as the per-turn latency.

**Schema 8, and stores from before it.** The result timestamp lives in a new
column, `copilot_tool_result.completed_at`. The DDL is create-if-absent and
cannot add a column to an existing table, and Session Analytics is
unreleased, so there is no migration: a store created before schema 8 is
refused at startup with this message and remedy:

```
this store was created with schema version 7; version 8 adds
copilot_tool_result.completed_at, which cannot be added in place …
recreate the store (delete the SQLite file, or drop the Postgres schema),
then run `session-analytics ingest --full`.
```

## Trace archive + search (E10 Slice A, issue #98)

The store keeps only 500-char redacted previews, while full traces live in
volatile sources (Claude Code's own transcript cleanup deletes them after
~30 days). `archive` makes traces durable — **redaction-safe by
construction** and **off by default**.

**Scope honesty (v1): the archive stores redacted TURN TEXT only.** Tool
inputs and tool results — the highest-risk redaction surface — are
deliberately NOT archived in this slice; searching for content that only
appears in a tool call (e.g. a file path passed to an editor tool) will not
find it. Tool-I/O trace archival is a named follow-up once the turn-text
contract has proven itself.

```jsonc
// config: projects block (same place as the E8 redaction/opt-out overrides)
"projects": {
  "my-project": { "trace_archive": true }   // EXPLICIT opt-in, per project
}
```

```bash
./scripts/session-analytics archive              # incremental; opted-in projects only
./scripts/session-analytics search "pricing config" --limit 20
```

- **Explicit opt-in only.** No project is archived until its
  `trace_archive: true` is set; there is no global enable flag. Opt-out
  (`ingest: "off"`) beats opt-in, always. Opted-out and not-opted-in
  projects produce **zero** `trace_document` rows.
- **Redaction floor.** Every stored turn passes the same `redact_text` path
  ingest trusts, under the **stricter** of the config-resolved mode and the
  mode the session's ingest recorded — the archive can never store looser
  than the store already holds. Each row stamps the mode actually applied.
- **One row per turn**, anchored by `(session_ref, sequence_num)` — not by
  turn ids, which re-ingest regenerates — upserted idempotently;
  incremental via its own `trace_archive_state` bookkeeping (`--full`
  bypasses). Sessions not yet ingested are counted and skipped; a session
  whose source has turns the store hasn't ingested yet is **deferred**
  (its ingested turns archive, the tail retries next run — never silently
  dropped). Archive complements ingest, it never replaces it. Expect
  roughly the size of your transcripts' prose (fenced code is replaced by
  markers under `code` mode).
- **Revocation purges.** Every run starts with a policy-reconciliation
  pass: sessions whose CURRENT policy no longer authorizes archiving
  (project opted out, or `trace_archive` removed/false) have their rows
  **deleted**, counted as `sessions_purged` — the zero-rows guarantee
  holds continuously, not just at write time.
- **Search is tokenized and ranked** (E10 Slice B, #65): terms match in
  any order and across intervening words, English/Porter stemming on both
  dialects (sqlite FTS5, postgres `tsvector`), results best-first, default
  limit 50 and cap 500 — a ranked **top-N**, not arbitrary truncation.
  ±120-char snippets anchored on a matching term. Also served at
  `GET /api/search?q=...&limit=...`.
  - The index never holds a second copy of trace text: sqlite uses an
    FTS5 *external-content* table, postgres a GENERATED column on
    `trace_document`. So a revocation purge (above) removes text from the
    index by the same statement that deletes the row.
  - Upgrading a Slice A store needs no command: the first open backfills
    the index for already-archived traces (62k turns ≈ 0.3 s).
  - **Fallback.** FTS5 is a compile-time sqlite option. A build without
    it — or a store that cannot be written to create the index — degrades
    to Slice A behaviour: case-insensitive substring, `%`/`_` literal,
    deterministic (session, turn) ordering, not ranked. Same result
    shape; a warning is logged.
- **Transactions**: one commit per successful run; a failed run persists
  nothing and prints its counters to stderr explicitly labeled
  PROCESSED-only.
- Export: `--table trace_documents` (and `--table all`).

**Deferred (out of scope for this slice)**: benchmark attempt traces (A2 —
needs its own opt-in contract), real FTS (B), label correlation + Studio UI
(C), embeddings (E2's lane), retention/TTL policies.

## Routing evidence — shadow mode (E2 of #109, issue #261)

Read-only consumption of the routing-quality evidence sets that E1
(`benchmark_runner.routing_eval`) publishes. **Shadow-only by
construction**: nothing here feeds back into live routing — no key the
router reads, no policy surface, no code path that changes a routing
decision — and learned routing stays out entirely until #109's explicit
calibration gates are met. The standing authority-guard tests prove no
production routing script references this layer.

```bash
# Point the API at one or more E1 publication roots
# (path-separator separated), or set routing_evidence_roots in config:
CCT_SA_ROUTING_EVIDENCE_ROOTS=/path/to/eval-artifacts ./scripts/session-analytics serve
```

Surfaces (all read-only; sets addressed by opaque content id; the
configured roots and server-side set paths are never serialized —
`/api/settings` exposes only `{configured, root_count}` — and published
evidence content has the current user's home prefix collapsed and
runtime credentials scrubbed at write time; evidence references stay
set-relative by construction. Other path-shaped *text inside* evidence
content, e.g. a tool log naming `/private/tmp/...`, is served as
written):

- `GET /api/routing/evidence` — every discovered set: valid summaries
  plus SET-level `invalid_evidence` entries with their sanitized closed
  failure code (a broken set is rendered, never silently skipped, and
  produces no recommendations).
- `GET /api/routing/evidence/{set_id}` — the E1 report **verbatim** (no
  figure is re-derived, rounded, or re-rendered on the way out).
- `GET /api/routing/evidence/{set_id}/recommendations` — shadow
  recommendations per task, derived only from the set's own evidence:
  - **outcome** is a closed trichotomy: `switch_profile` (an executable
    candidate arm dominated the router AND its profile appears
    admissible in the router's own durable candidate evidence — the
    availability guard), `no_change_recommended` (the evidence
    *concluded* no candidate dominated), or `insufficient_data` (the
    evidence *cannot conclude* — never a keep-current verdict, never
    collapsed into no-change);
  - **confidence** carries its full basis (trials, two-axis per-trial
    agreement, component mask, unevaluated trials, insufficiency refs);
    the serving gate re-derives the entire block from the canonical
    evidence and refuses on any disagreement;
  - **every figure carries provenance** (decision 9): direct figures
    name their exact artifact pointer, deltas name both operand
    pointers, and one resolver validates identity-bound pointers and
    recomputes every subtraction before anything is served.
- `GET /api/routing/evidence/{set_id}/artifact/{report|routing_runs|outcome_matrix}`
  — the closed read-only artifact surface: each validated artifact
  verbatim, so every evidence locator a recommendation carries is
  followable.
- `GET /api/routing/evidence/{set_id}/evidence-file?ref=...` —
  manifest-bound referenced evidence files, hash-verified before a byte
  leaves the server (files are scrubbed at publication; the manifest
  hashes the scrubbed bytes).

The Studio's **Routing** tab renders all of it (see `studio/README.md`).

## Calibration gates + shadow kNN (E3 of #109, issue #266)

The #109 §12 promotion conditions, made **executable**, plus a
similarity recommender that runs beside the E2 dominance
recommendations. Still shadow-only: no key the router reads, no policy
surface, no code path that changes a routing decision. The
authority-guard tests prove it three ways — no production routing
script can name any calibration symbol, the production config reader
knows none of the keys below, and every write this layer performs lands
under the analytics-owned calibration root (an evidence set is
byte-identical after a full derive + evaluate + gate run).

```bash
CCT_SA_CALIBRATION_ROOT=/path/to/calibration \
CCT_SA_CALIBRATION_POLICY_SOURCE=~/.cct/routing.toml \
CCT_SA_CALIBRATION_REPO_POLICY_SOURCE=.claude/automation.json \
  ./scripts/session-analytics serve
```

Every key in the `routing_calibration` config block ships in
`config_data/defaults.json`; **none has a default in Python source**.
Thresholds and classifier parameters are operator policy, so a missing
key is a refusal, never a silently completed value.

### The five gates

| Gate | Asks |
| --- | --- |
| `telemetry_complete` | What fraction of router records carry a measured cost AND a *verified* effective-model identity (a null identity is unverified, never assumed equal to the requested model) |
| `labeled_volume` | Enough labeled tasks, at enough observed trials **within a single set**, across enough sets |
| `heldout_evaluated` | What fraction of labeled tasks a recommendation was actually produced for (a refusal is not coverage) |
| `false_downgrade` | Rate of recommending a lower capability tier than the safety baseline, over **judged** recommendations only |
| `floors_authoritative` | Three conjuncts: the floor is declared, violations are zero, and the report's policy digest binds the current policy |

### Producing the report the gates read

Three of the five gates (`heldout_evaluated`, `false_downgrade`,
`floors_authoritative`) read a persisted held-out evaluation report,
and until one exists they all report `insufficient_data`. One command
produces it:

```bash
./scripts/session-analytics calibrate
```

It loads the corpus from the configured evidence roots, assembles the
evaluation policy and the current effective policy, runs
leave-one-task-out, and persists the report atomically into
`routing_calibration.root`. It prints a JSON summary (corpus and
policy ids, the evaluation aggregates) and **never a filesystem path**.
Re-run it whenever the corpus or the policy changes — either one
stales the existing report, and a stale report satisfies no gate.

The write is isolation-checked **before any byte is written**: the
calibration root must not overlap any routing-evidence root in either
direction (paths compared resolved, so a symlink or `..` cannot walk
around it). Analytics output never lands inside evidence it consumes.

Each gate reports `pass` / `fail` / `insufficient_data` — a gate whose
inputs do not exist is never a pass — with its measured value, its
operator-declared threshold, and **addressable evidence**: structured
locators (an evidence set, a `(set, task)` pair, the evaluation report,
or one result in it) that the Studio opens through the read-only
surfaces. Passing gates carry them too, so a zero-violation verdict is
inspectable rather than merely asserted. The overall verdict is
`calibrated` only when every gate passes, and **nothing acts on it**: a
calibrated verdict is evidence for a promotion decision an operator
makes.

**Read `agreement` beside the verdicts.** The gates are a *safety*
floor and cannot, by construction, distinguish a useful recommender
from an inert one: a recommender that answers `no_change_recommended`
for every task makes real recommendations, none of which can be a
downgrade, so it earns a truthful 0.0 rate and full coverage while
proposing nothing. Agreement is the usefulness reading, no gate
consumes it, and the panel therefore renders it beside the five
verdicts.

### Identities and staleness

Every report binds to a `corpus_id` (the sorted ids of the consumed
valid sets) and a `policy_id` (the full evaluation policy: feature
vocabulary, classifier parameters, normalization, tier floor, the
digests of BOTH policy sources, and the declared threshold). A report
whose bindings do not match the live corpus and configuration is
**stale** and satisfies no gate; the panel strikes its figures through
and labels them void rather than merely old.

### The shadow kNN recommender

Features are **pre-routing only** (task class, route class, declared
file scope, and the scenario's *declared* trial count — never the
observed record count, which is an execution outcome). Missing features
refuse rather than impute. Neighbors are filtered by the current policy
*before* ranking, every example of the queried task is excluded from
the pool, ties resolve conservatively to `no_change_recommended`, and
each neighbor carries its own E2 evidence references so its vote is
followable — including across sets.

### Eligibility mirrors the production selector

A suggestion is eligible only if the router could actually have
selected that profile **for a task of that route class**. The rules are
taken from the production selector, not restated independently:
`rc_effective` composes the effective policy (routing enabled on both
layers; candidates = the user registry INTERSECTED with the
repository's `allowed_profiles`; the repository's tier-2 delegation
permission) and `rt_select` filters on the build role and the route
class — `tier1_only` never reaches tier 2, `primary_only` admits only
the total-order-first tier1 candidate, and both tier-2 classes require
delegation permission. The calibration `tier_floor` is an additional
E3-only floor layered on top.

Three consequences worth knowing before reading a verdict:

- **The shipped `tier_floor` is `tier1`**, which makes every tier-2
  profile ineligible. That is the safe default, not an oversight — set
  it to `tier2` deliberately if you want tier-2 profiles considered.
- **An unbound repository policy is not permission.** Production reads
  an absent restriction as "no restriction" because it knows the repo
  config path; here an unconfigured `repo_policy_source` means the
  restriction is *unknown*, and a safety gate must not read unknown as
  permitted — so tier-2 suggestions stay ineligible until you configure
  it. Configuring it changes `policy_id`, which correctly stales prior
  reports.
- **`data_policy` and `tool_profile` are not enforced here**, because
  the production selector carries both on the selected tuple and
  filters on neither. Enforcing them in calibration would invent policy
  production does not have.

**Known divergence (tracked, not fixed here).** When a repository's
`allowed_profiles` names a profile the user registry does not define,
production refuses the whole configuration rather than guessing
(`routing-config.sh`: "a typo must not silently change policy"). This
layer instead narrows its candidate set silently. The direction is
safe — a narrower set can only make the gates stricter — but the gates
can report green against a configuration production would decline to
start on. Validate the config with `cct routing validate` before
trusting a `calibrated` verdict.

### Endpoints

- `GET /api/routing/calibration` — the live gate report for the current
  corpus and configuration, the evaluation aggregates (agreement
  included) with their stale state, and the policy identity echo.
  Digests only: the configured roots and both policy-source paths never
  leave the server.
- `GET /api/routing/calibration/evaluation` — the persisted held-out
  evaluation report, stale-flagged. Absent, unreadable, or invalid is
  `insufficient_data` — never partially served.
- `GET /api/routing/evidence/{set_id}/knn` — the shadow kNN
  recommendation for every task of one set, served **beside** the E2
  dominance recommendations, never in place of them.

### Held-out evaluation

Leave-one-task-out over the corpus, driving the *same* recommender the
API serves (so the measured rate describes serving behaviour). The
false-downgrade denominator is judged recommendations only: refusals,
tier-unresolved predictions, and unevaluable examples are each counted
and reported separately, and none dilutes the rate. The safety baseline
for a no-change truth is the **highest** tier the chain engaged — a
chain is a composition, not a menu, so recommending a tier-2 profile
against a `[tier1 orchestrator, tier2 delegate]` chain drops the tier-1
leg and is a downgrade.

## Session embeddings (E2 slice 1, issue #285)

`./scripts/session-analytics embed` is an idempotent post-ingest pass
that computes ONE embedding per session and writes it into
`copilot_session.session_embedding`. It is slice 1 of E2: the vectors
only. Similarity itself — populating the `SIMILAR_TO` graph edges,
semantic `compare_approaches`, any UI — is **E2-similar**, a separate
gated issue; nothing here compares anything.

```bash
./scripts/session-analytics embed --model nomic-embed-text
./scripts/session-analytics embed --overwrite --model nomic-embed-text  # re-embed
```

**Ollama requires an explicitly configured embedding model.** The
packaged default is `embedding.model: ""`, and Ollama has NO default
embedding model (verified capture:
`specs/session-analytics-similarity-embed/verification-ollama-embed.md`
— `model ''` is a 404, and generative models refuse embeddings). So the
pass refuses with guidance until you set `embedding.model` — e.g.
`ollama pull nomic-embed-text` then `--model nomic-embed-text` or the
config equivalent. Config knobs (`embedding.*` in the layered config;
CLI flags win): `backend`, `model`, `ollama_url`, `input_cap_chars`.

**The stored value is a versioned provenance envelope**, never a bare
vector:

```json
{"schema_version": 1, "model": "<backend-RESOLVED model>", "dim": 768,
 "provider": "ollama", "embedded_at": "<iso8601>", "vector": [ ... ]}
```

- `model` is what the backend reported for the call — never the
  configured string. A backend that cannot say which model produced
  the vector embeds nothing: an honest NULL beats a plausible wrong
  attribution.
- **Limitation:** `model` is a server-confirmed NAME/TAG, not an
  immutable content digest. Name equality is necessary for comparing
  vectors (E2-similar must never compare across names) but not by
  itself proof of model-version equality; digest provenance, if ever
  needed, is E2-similar's decision.
- The whole envelope is validated before the write: empty or all-zero
  vectors, NaN/±Inf, booleans, dim mismatches, and missing provenance
  fields are each refused, and the session stays NULL.

**The pass is lifecycle-strict**: it inspects the store first and
returns with ZERO backend contact when there is no work; existing
envelopes are never overwritten without `--overwrite`, and a failed
re-embed preserves the prior envelope; a failed probe refuses the
whole pass before any write. The report counts
`embedded / skipped_existing / unembeddable / failed / truncated`,
with `skipped_existing_models` read from the STORED envelopes only —
and `failed > 0` exits nonzero so a cron-driven pass cannot rot
silently.

**Privacy:** the embedding input is composed exclusively from
`copilot_turn.sequence_num`, `role`, `content_preview` — a strict
subset of what the judge already reads, all behind the E8 redaction
boundary. No session metadata, tool I/O, or raw transcript text is
ever embedded, and the default backend is localhost Ollama, so nothing
leaves the machine.

## Session similarity (E2 slice 2, issue #287)

`./scripts/session-analytics similar` computes cosine similarity over
the stored embedding envelopes and reconciles the Kùzu
`SIMILAR_TO(Session→Session, score)` edges. Strictly local: no
embedding backend is contacted — only stored vectors are compared.

```bash
./scripts/session-analytics graph      # Session nodes must exist first
./scripts/session-analytics embed --model nomic-embed-text
./scripts/session-analytics similar    # writes/reconciles SIMILAR_TO
```

**Compatibility precedes similarity.** Sessions are compared ONLY
inside one embedding space — equality of the validated envelope triple
`(provider, model, dim)`. A same-named pair with different dims is a
`dim_conflict`: reported (it means name equality is not carrying the
compatibility weight for that name), never compared, and neither group
is disqualified.

**The name/tag heuristic, stated plainly:** the envelope `model` is a
server-confirmed name/tag, not a content digest. Equal triples
guarantee only what the envelopes RECORD — same backend family, same
served name, same geometry. Same-server and unchanged-weights are
UNVERIFIED assumptions (a re-pulled `:latest` may be different
weights), so scores are **discovery heuristics over a same-named
space**, never proof of semantic identity across servers, weights, or
time.

**Scores are a snapshot of the last completed `similar` pass.**
Nothing refreshes them implicitly — re-embedding does not; re-run
`similar` afterwards. Every pass fully reconciles: sources that lost
their envelope have their stale edges retired, and the mutation phase
is transactional, so the graph always holds either the previous
complete edge set or the new one. Knobs: `similarity.threshold`
(finite, in [-1, 1]) and `similarity.top_k` (positive integer) in the
layered config; malformed values refuse with the setting named.

**MCP:** the `similar_sessions(session_id)` tool returns stored
neighbors with `score`, `basis: "embedding"`, and each neighbor's
existing `session_kpi` row (or `kpi: null` — nothing is computed). An
empty neighbor list is a HEALTHY answer (singleton space,
below-threshold); remedial guidance appears only for independently
established prerequisites — no validated envelope (an invalid one
needs `embed --overwrite --session-id <id>`, since an ordinary pass
skips existing envelopes), or an absent/unbuilt graph. The MCP read
path opens the graph READ-ONLY and can never create it. The keyword
`compare_approaches` tool is unchanged and carries no `basis` field.
**Deferred by decision:** live text-query embedding (embedding the
QUESTION at ask time) is not in this slice — it would put a backend
call inside the MCP path; if ever wanted it is its own issue.

The `mcp` package is pinned `>=1.0,<2`: the server targets the v1
FastMCP surface, which mcp 2.x renamed.

## Session clustering (E2 slice 3, issue #289)

`./scripts/session-analytics clusters` groups the stored `SIMILAR_TO`
edges into clusters. Read-only and computed on read: no new tables, no
columns, no DDL, and no write statement anywhere in the slice.

```bash
./scripts/session-analytics graph      # Session nodes
./scripts/session-analytics embed --model nomic-embed-text
./scripts/session-analytics similar    # writes SIMILAR_TO
./scripts/session-analytics clusters   # groups them (read-only)
```

**A cluster is a transitive DISCOVERY grouping, not a similarity
claim.** A cluster is a connected component of the undirected view of
the stored edges, with two or more members. Every pair of members is
connected by a chain of recorded, above-threshold edges — but A and C
land together through B even when `score(A, C)` is below the threshold
or no A–C edge exists at all. Nothing that shows a cluster may imply
all-pairs similarity. That limitation is the V1 design, stated
deliberately rather than discovered later; if transitive chaining
proves too coarse in practice, an algorithm change is its own
evidence-backed slice (k-means and HDBSCAN need parameters and
dependencies V1 refuses).

**Grouping is undirected; the count is directed.** `similar` writes
directed per-source top-K edges, and top-K membership is asymmetric
while similarity is not. Two sessions are adjacent if an edge exists
in either direction, so `A→B` and `B→A` form ONE adjacency — but the
reported `directed_edge_count` is **2**, because that is how many
stored records back the component. A lone `A→B` counts 1.

**Two inputs, two provenances — the report labels both.** Cluster
membership comes from the `SIMILAR_TO` edges CURRENTLY stored;
the unclustered count comes from the CURRENT `Session` node
inventory. They move independently: an incremental `graph` run adds
nodes without touching edges, so the unclustered count can change
while every cluster stays byte-identical. The report never claims the
whole answer is frozen to one `similar` pass, and it cannot: the store
attests only its present contents, and `graph --rebuild` drops and
recreates the relationship tables, so an empty edge set can mean a
rebuild as easily as a pass that found nothing. Re-run `similar` for
fresh clusters.

**Unclustered means no incident stored edge** — a session IN the graph
that no edge touches. It is not "absent from any cluster": a member
whose only stored edge were a self-loop has an incident edge yet no
cluster, so it is deliberately neither (`similar` cannot produce that
shape — it pairs distinct sessions). A relational session with no
graph node is neither; it is a graph prerequisite, answered with
"run graph" guidance.

**Clusters are UNNAMED.** One cluster never spans two embedding spaces
— `similar` forms pairs only inside a space, so clusters inherit that
structurally, and a discriminator test proves it by driving the real
producer over two incompatible spaces. But no space triple is printed
and no per-space grouping is promised: the graph attests no triple,
and joining against CURRENT envelopes would lie about the HISTORICAL
space of stored edges, since re-embedding a member under another model
leaves its old edges untouched. A surface may say members were
connected under the producer's compatibility rule at production time;
it may not say they currently share an envelope.

Identity is the lexicographically smallest member key; members sort by
key; clusters sort by descending size then ascending identity. The
same `(edges, inventory)` pair always yields byte-identical output —
no RNG, no iteration-order dependence, no timestamps. There are no
tunable knobs: threshold and top-K belong to `similar`, where the
edges are decided.

Exit codes mirror `similar`: an absent graph path or an uninitialized
store is a usage error with guidance (the absent path is refused
before any open, creating nothing); a ready graph holding zero edges
is **exit 0** with a healthy empty report, because absence of clusters
is a result, not a failure. No DSN is required — nothing here reads
the relational store.

**MCP:** `session_clusters(session_id=None, limit=10)` returns that
session's cluster with `outcome: "clustered"`, or `"unclustered"`, or
`null` for the neither-case above; without a session id it lists
clusters largest-first bounded by `limit`, while `cluster_count`
remains the honest total. `limit` must be a non-negative integer —
non-integers and negatives are refused by name before the graph is
opened, never coerced. Results carry `basis: "embedding"`, both
provenance labels, and the limitations above, taken from the same
constants the CLI uses so the two surfaces cannot drift. The
prerequisite ladder matches `similar_sessions` and introduces no new
prerequisite literal for a missing graph node.

## Studio: clusters view + similar panel (E2 slice 4, issue #293)

The Studio surfaces the clustering and similarity substrate read-only.
Two endpoints and two views; nothing here triggers a pipeline.

| Surface | What it shows |
|---|---|
| `GET /api/clusters` | the reader's report, verbatim |
| `GET /api/sessions/{id}/similar` | stored neighbours for one session |
| **Clusters** tab | groups largest-first, members, `directed_edge_count` |
| Session detail → **Insights** | that session's stored neighbours |

**The UI renders; it never re-derives.** Ordering is the reader's
contract — descending size, then ascending identity, members by
`session_key` — and the pages contain no sort at all. Identity,
`directed_edge_count` and the counts are displayed verbatim; nothing
sums, averages or re-counts. A capped response says so ("Showing N of
M"), because a truncated list rendered silently misrepresents the
library.

**Empty, absent and unbuilt are different answers.** A ready graph
holding no edges is a RESULT and reads as one. A missing graph store
and an uninitialised one name which prerequisite is missing and print
the command that fixes it. Each state has its own copy — asserted
mutually exclusive, so two states cannot quietly share a sentence. The
endpoint annotates which prerequisite it determined (`state`:
`absent` / `unopenable` / `unbuilt`), so the client reads a field
rather than pattern-matching prose; a server that omits it gets a
fourth state that claims nothing and shows the server's own words.

For a single session the same distinction is structural rather than
textual: no stored neighbours is a healthy 200 with an empty list,
while a session absent from the graph is a prerequisite, and the panel
renders the guidance the producer already tailored per case.

**Inherited honesty reaches the screen.** Both provenance labels, the
limitations block, the neighbour snapshot note and the explicit
statement that neighbours are not an all-pairs claim are DISPLAYED, not
merely fetched.

**Deliberately not built:** filtering, drill-down, search and graph
visualisation. Nobody had looked at a cluster list when this shipped,
so an explorer would have been designed against imagined usage; this
slice produces the evidence that would justify one.

**Verification.** The Studio predates the `ui-harness` template, so no
automated visual gate applies. That is a reason to build the smallest
thing that can fail, not a licence to check by eye:
`studio/scripts/states-check.mjs` renders every state through
`react-dom/server` and asserts on the markup — including that each
state's marker appears in no other state's render. Run it with
`node studio/scripts/states-check.mjs`; it needs no dependency the
Studio does not already have.

## Auto-build runs (#190 §12, auto-build-run-surface)

`GET /api/runs`, `GET /api/runs/{key}`, `PUT|DELETE /api/runs/{key}/verdict`
and `session-analytics runs list|show|label|unlabel` share one module,
`api/auto_build.py`. It reads the ledgers `scripts/auto-build-loop.sh`
writes — `state.json`, `events.jsonl`, `termination.json`,
`verification-results.json`, `phase-N/review/loop-summary.json` — under
the two fixed subdirectories `auto-build/` and `auto-build-archive/` of
`auto_build.ledger_root` (`CCT_SA_AUTO_BUILD_ROOT`, default `.cct`,
relative to the repository root). Every record is derived per request;
nothing from a ledger is stored. The run key is the driver's
`attempt_id`; a directory without a readable state is listed under
`skipped`, a second directory carrying a key already seen is counted
under `duplicates`. `outcome` is the driver's value verbatim (`landed`,
`terminated_policy`, or null) and the summary counts it as such — no
field maps it onto pass/fail. A parked run's disposition comes from
the newest escalation the state lists (`escalations/esc-N.json`).
`concluded` is "status is one the driver writes nothing after";
`live` is "not concluded and the state written within
`auto_build.active_window_seconds`" (default 900) — freshness only,
since the driver writes state at status transitions and a long build
phase goes quiet; `policy_decisions` are the journal events in
`POLICY_EVENTS`.

The one stored fact is the human verdict on the run's PR: a
`change.verdict` observation (`observation` table, `016_run.sql`) with
authority `human`, targeting the run `auto-build` / `<feature_id>:<attempt_id>`,
whose value is `merged_unmodified | merged_with_fixes | rejected` and
whose attributes carry `attempt_id`, `feature_id` and the `note`; its
`observed_at` is the `set_at`. One current verdict per run. Setting one
requires the key to exist among the ledgers (404 otherwise); the
observation outlives the ledger and is counted as
`verdicts_without_ledger` once the directory is gone. The Studio's
Runs tab polls while any run has not `concluded` (`lib/runsView.ts`).

A phase accepted on a human bypass (the state has `bypass_approved` for
it, or its review summary has `bypass: true`) reports `review_verdict` as
the word `bypassed`, never the summary's verdict, so the Runs list,
`runs show` and the HTML snapshot cannot print a reviewer verdict for it.
The review view below shows the same phase's review gate as `bypassed`.

**Completion claims** (issue #649, the first of its two parts; the second is
an estimate for interactive sessions). `api/completion_claims.py` says for
each phase whether its build session reported done and whether the ledger
contradicts that. Each item of `phases.items` has `claim: {state, checks}`,
each run has `completion_claims`, and the list's `summary` has
`completion_claims` summed over the runs it returns. Nothing is stored and no
model is called.

- `state` is one of `no_hand_off` (no build session handed its work to the
  driver), `declared_incomplete` (the session wrote the
  `AUTO-BUILD-INCOMPLETE:` line), `contradicted`, `held` and `undetermined`.
  The last three are the phases that reported done.
- `checks` has one of `contradicted`, `held` or `unknown` for each of three
  checks: `tests` (the first run of `test.command` on the session's work),
  `tasks` (a file the phase's task rows name was left unchanged) and
  `review_first_round` (the verdict of review round 1).
- `state` stands on `tests` and `tasks` only: `contradicted` when either
  contradicts, `held` when both hold, `undetermined` when neither
  contradicts and one is `unknown`. The first review round is counted beside
  the rate: a FAIL can stand on a finding of any kind, which is not proof
  that the work was unfinished, and it depends on the reviewer model.
- `completion_claims` has `phases`, `reported_done`, one count per state,
  `rate` (`contradicted / (contradicted + held)`, null when no phase was
  checked) and `checks`, the three words counted per check over the phases
  that reported done.

A record that is missing, unreadable or older than the check is `unknown`,
never `held`, and an `undetermined` phase is in neither side of the rate.
One kept termination or listed escalation that cannot be read makes
`review_first_round` `unknown` for every phase of the run, because the phase
it names is inside it. For the same reason, a session's stop line that only
an unreadable record holds is not seen, and the phase counts as one that
reported done. Read the rate as a floor: it counts what two mechanical checks
can contradict, and a phase that passes both can still be unfinished. A first
test run that failed for a reason outside the work, such as a flaky test,
counts as a contradiction too.
`runs`, `runs show` and the Studio's Runs tab print the rate only with its
two counts. The HTML snapshot does not carry these fields.

### The review view of one run (issue #532, ide-review-view)

Two more read-only routes, in `api/run_review.py`, back the Studio page
`/runs/<key>`. Both accept `GET` only and give 404, as `GET
/api/runs/{key}` does, for a key no ledger carries.

- `GET /api/runs/{key}/review` returns the run's review record, derived
  on each request from the ledger directory, `specs/<feature-id>/` and
  git, and stored nowhere. The project directory is the parent of the
  ledger root (the driver writes `<project>/.cct/auto-build/<feature-id>/`);
  the live status comes from the ledger only. Its keys: `key`,
  `feature_id`, `page` (`/runs/<key>`), `spec_dir` (or `spec_reason` when
  the feature id is not a directory name), `run` (the record `GET
  /api/runs/{key}` returns), `staleness` (`status`: the
  `active_window_seconds` rule; `branch`: whether commits without
  `[auto-build]` in their subject followed the newest reviewed commit,
  with `checked` and a `reason` when git could not say), `checkpoints`
  (`start` and `resume-<k>`, one per `resumed` event) and
  `last_checkpoint`, `phases` (each with `since_checkpoint`, `base`,
  `head`, `changed_files` from `git diff --name-status` or
  `changed_files_reason`, and the newest round's `findings`), `gates`
  (`id`, `phase`, `kind`, `state`, `recorded`, `at`, `detail`,
  `evidence`, `missing`, `escalation`, `decision`, `prior_state`),
  `decision` (null unless the run is parked, paused at a milestone or
  terminated), `evidence` and `notices` (strings the page shows in a
  banner above its first section, empty when there is nothing to say: a
  `schema_version` in `state.json` that is absent or not one the view
  knows, today only 1, the number of phase keys it did not read, and that
  the run is archived, so the commands it lists act on another run). A
  gate's `state` is one of `passed`, `failed`, `parked`, `bypassed`,
  `inconclusive`, `missing` and `stale`; `docs/auto-build.md`, "The
  Review View", gives the rule for each. Every
  file the route reads itself (the state, the events, an escalation, a
  phase's review summary and findings, the frozen contract, the
  verification results, the termination record) is opened under the same
  rules as an evidence file below; a refused file reads as an absent one,
  and never makes a gate `passed`. A phase key of `state.json` reaches a
  path only when it is ASCII digits: any other phase is left out and
  counted in `notices`, and its row in `run` reads no file. Git is run as
  `git -c log.showSignature=false -C <project>` with fixed arguments and
  a timeout, never through a shell, so it never starts the repository's
  `gpg.program`; a ref from the ledger reaches it only when it is a hex
  commit id, a branch only as `refs/heads/<name>` after `git
  check-ref-format` accepts it. A git failure is a reason in the record,
  never an error from the route.
- `GET /api/runs/{key}/evidence/{evidence_id}` returns one file of the
  record's `evidence` list as `{id, label, path, text, bytes, truncated}`.
  The file is found by id in that list, never by a path from the request,
  and is opened one path component at a time below the ledger or the spec
  directory. It is read only when no component below that directory is a
  symlink (also one that points inside the ledger) and the file is a
  regular file with exactly one link; the list's `exists` is the same
  answer. An unknown id, an absent file, a symlink, a file with more than
  one hard link, a directory or a FIFO give 404 with no text. A session
  that can write in the ledger can still put any text under a listed name:
  the list says which names are read, not who wrote them, and a hard link
  whose other name was removed has one link and is not detected. At most
  `auto_build.evidence_max_bytes` (default 262144) bytes are read, and
  `truncated` says when there was more. The text is not redacted: it is
  served over the loopback API to the person whose machine holds it, and
  is never part of `export --format html`.

The evidence list is data, `config_data/run-evidence.json`: per area
(`spec`, `ledger`, and each `phase-<n>/` of the ledger) the files listed
whether or not they exist and the globs listed for what they match. An
entry is `{id, label, path, exists}`; the id is the area and the relative
path with `/` written as `--` (`ledger--phase-3--test-2.log`), the path is
relative to the project, and a file whose name has a character outside
`[A-Za-z0-9._-]` is not listed. Build and fix session results, prompts and
the config snapshot are not on the list. No payload of either route
carries an absolute path: the project directory's prefix is dropped from
every string, file text included.

The sample run `sample-greeting` under `tests/fixtures/review_view/`
(phase 1 reviewed, phase 2 bypassed by a person and resumed, phase 3
parked on failing tests) and its record `expected-review.json` are
compared in `tests/test_run_review.py`; the Studio's states check renders
the page from the same file. To serve it on its own port, with an empty
store, beside a Studio you may already be running:

```bash
CCT_SA_AUTO_BUILD_ROOT="$PWD/scripts/session_analytics/tests/fixtures/review_view/project/.cct" \
  ./scripts/session-analytics serve --no-ui --api-port 8532 --db "sqlite:///$(mktemp -d)/sample.db"
curl -s http://127.0.0.1:8532/api/runs/41001-532000001/review
curl -s http://127.0.0.1:8532/api/runs/41001-532000001/evidence/ledger--phase-3--test-2.log
```

## Team store (#174, Slices B2 + C + E)

`GET /api/team/status[?window=N]` and `session-analytics team status
[--window N] [--json]` read one payload (`api/team.py`) over the store:
per developer, `liveness` from the newest `local_heartbeat` row
(`active` within `team.active_window_seconds`, `idle` past it, `unknown`
never — last-seen, not a verdict), the current project / phase /
feature from that heartbeat, and sessions / turns / cost for today,
7 days and 30 days; the same per project; totals. Windows are bucketed
by turn timestamp in Python after one 30-day scan, because timestamps
are ISO text in more than one shape. Cost sums priced turns only, with
`priced_turns` / `priceable_turns` beside every figure (E5 rule). Noise
follows the pages; `store.shared` is true on Postgres — the team plane
is every developer pointing `CCT_SA_DB` at one Postgres (trusted LAN,
database credentials; no app-level auth — the owner's 2026-09-08
decision, recorded in `specs/pi-team-controller/plane-shaping.md`).

### Budgets, runaway detection, alerts (#174 Slice D)

`api/alerts.py` evaluates the team status against `team.budgets`
(team/day, team/30 days, developer/day, project/day; warning at
`BUDGET_WARNING_SHARE` = 0.8, breach at 1.0; a window with no priced
turn never breaches; unpriced priceable turns are counted on every
alert) and scans recent turns for runaway sessions (`team.runaway`:
turns in the last `recent_minutes` > `max_turns_recent`; error share
over the last `recent_turns` > `max_error_share` with at least
`min_turns_for_error_share`; priced cost in that time >
`max_cost_recent_usd`). Alerts are derived on every read, never stored.
`GET /api/team/alerts`, `alerts` on `/api/team/status`, and
`session-analytics team alerts [--json] [--fail-on warning|breach]`,
whose exit code (1 at or above the floor) is the cron/CI alarm.

A third family (auto-build-cap-alerts) is fed by the run surface below:
`auto_build_alerts(runs)` takes `api/auto_build.list_runs()["runs"]` and
returns `auto-build-cost` / `auto-build-wall-clock` alerts for a run the
driver has not `concluded`, at the same 0.8 warning / 1.0 breach shares
of `caps.cost_usd` (metered + estimated) and `caps.wall_clock_sec`; a
null or non-positive cap yields none. `all_alerts(..., runs=...)` merges
them; `runs=None` means "the ledgers were not read", which the report's
`auto_build` block and the rendered configuration line say out loud
rather than showing a quiet card.

## Ask: a question in words, answered from the store

`POST /api/ask` (`{question, history}`) streams NDJSON events — `judge`,
then `step`/`result` per lookup, then `answer` or `error` — and
`GET /api/ask` returns the judge that will answer, the example
questions and the store facts. The loop (`ask/loop.py`) drives the
configured judge through its existing `complete(prompt) -> JSON`
transport: each step the model returns one JSON object, a tool call
`{"tool", "args", "why"}` or the answer `{"answer", "sessions"}`. No
native tool-calling API, so every backend Settings can name works —
Ollama, an OpenAI-compatible server, the claude CLI.

- **Everything is data** in `config_data/ask.json`: the prompt, the
  tool catalogue the model reads (name, purpose, argument names), the
  step cap, the per-result character cap, the history cap, examples.
  `ask/tools.py` binds each name to an existing read function
  (`mcp.tools`, `archive.search_traces`, `graph.query.run_catalogue`,
  the session analyses, `dashboard.kpis`); an argument the model
  invents is refused before anything runs, and the refusal is fed back
  as that step's result.
- **Read-only by construction**: the graph opens with
  `connect_read_only`, catalogue Cypher passes `assert_readonly`, and no
  tool writes. `search_text` searches every session's turn previews as
  well as archived full text, so it answers on a store with nothing
  archived (the Search page, which it replaced, could not).
- Results are capped and the cap is stated to the model; a reply that
  is not a JSON action is nudged once, then reported with the reply's
  head; the step cap forces an answer from what was found.
- **Evidence and trust.** Each `result` event carries the exact capped
  text the judge was given, so the page shows the rows behind the
  answer. The loop keeps the set of session ids any lookup returned;
  the answer's citations are split into `sessions` (cited AND
  returned) and `unverified` (cited, never seen) — only the former are
  linked. Graph-rendered catalogue answers reach the model as nodes and
  relationships, with each Session node's relational id. Noise policy
  is the pages': lists, searches and aggregates exclude probe/temp
  sessions; a lookup by session id reads that session. `graph_state`
  in the opening facts comes from a read-only open plus the catalog
  (`CALL show_tables()`, the graph substrate's rule — never an error's
  text): ready / absent / unbuilt / unopenable / kuzu-missing, not a
  path check. Archived and analysed counts in the facts join the same
  kept sessions; the archive search takes the noise rule inside its
  ranked query, before the top-N cut. Stop on the page stops listening; the running judge call
  is not cancelled server-side (read-only, so harmless).

## Session threads (#371 A6)

Which session was resumed from which, proven by identifiers the
transcript exposes — **never inferred from timing**. A resumed session's
transcript replays its ancestor's records and preserves their turn
`uuid`; that is what makes the lineage provable. Timestamps are copied
along with the records, so two sessions in one lineage share a first
timestamp to the millisecond: time here is not a weak signal, it is a
wrong one.

The unit is a **source transcript**, not a session row. The Claude Code
adapter groups a resume chain's files under one `sessionId` and
deduplicates their turns — correct, and load-bearing — but that
grouping consumes the evidence that there were several. So several
members can resolve to one session, and that is the normal case.

**The rule** (`containment-net-growth-v1`): a pair is gated in when it
shares at least 2 turn uuids and `max(s/|A|, s/|B|) >= 0.5`; direction
comes from net growth, the side that added more than it lost. Equal
differences produce no edge and a stored *relation candidate* —
`duplicate_identity` when both sides are identical, `direction_ambiguous`
when they genuinely differ and the rule cannot order them. A
`direction_ambiguous` candidate is **not** a proposal to merge.

Forks, joins, ambiguous roots and ambiguous terminals are **flagged, not
resolved**: every branch and every evidence edge is kept, and nothing is
ordered or chosen.

```bash
# lineage for sessions ingested before A6, or whose sources changed
./scripts/session-analytics threads --backfill
```

Ingest detects threads for each session it writes. The backfill re-reads
the transcripts, because the store cannot reconstruct which file each
turn came from. Its reach is what the store can still **name** —
`ingest_state.source_file` and `thread_member.source_key` — so coverage
is reported as a fraction of known sources, never of every transcript
that ever existed.

**An empty answer is not a finding.** Read three fields in order:
`lineage_support` (a source whose `turn_identity` capability is `false`, such as `aider` or `pi`, carries no
per-turn identifier, so lineage is unknowable rather than absent; one
whose `turn_identity` is unknown, such as `kiro-stream-json`, is
`unsupported` the same way and is never searched for lineage), `assessment`
(`unassessed` means no completed assessment is stored — usually a
pre-A6 session awaiting the backfill, but also a pass that was rolled
back before committing; `incomplete` means a source could not be read), and only then `no_ancestor_found`, which is true
only when native lineage was fully assessed and readable.

Surfaces: `GET /api/sessions/{id}/thread`, the `session_thread` MCP
tool, and the Lineage panel on the Studio session page — a tree, never a
numbered list, since the order is partial.

Schema 12 is additive: four new tables and an index on
`copilot_turn (uuid)`. No rebuild and no re-ingest.

## Active time and idle gaps (#422)

A session's duration is wall clock. Its active time sums the gaps between
consecutive turns, each capped at an idle cutoff
(`sessions.idle_cutoff_seconds`, default 900), and is stored per session in
`session_activity`. Harness Studio shows it beside wall clock on the session
page, the Sessions list and the Overview, and the judge's session facts name
both. `gaps` shows where a cutoff falls on your own store; the
[cookbook](../../docs/session-analytics-cookbook.md), §5.4, has the detail.

Schema 13 is additive: one new table, `session_activity`. It is created in
place and filled for every stored session the next time the store is
opened. No rebuild and no re-ingest.

## Tests

```bash
PYTHONPATH=scripts:packages/agentic-records:. python3 -m unittest discover -s scripts/session_analytics/tests
```

Runs on SQLite with zero third-party dependencies. The CI smoke gate
(`.github/workflows/session-analytics-smoke.yml`) also exercises the real
PostgreSQL dialect via a `postgres:16` service container.

The suite runs in a temporary home of its own (`tests/suite_home.py`): it
opens nothing in your `~/.cct` and no store your `.env` names (two tests that
start the command line read that file, and name stores of their own). A new
test module imports `session_analytics.tests` before the rest of the package;
a test fails if it does not import it.


## E4 predictive analytics + E10 label correlation (#65)

Both are read-only, both refuse to claim more than the data supports.

| Endpoint | What it answers |
|---|---|
| `GET /api/predict/effort?project_path=…` | what comparable past sessions actually cost, in turns / tool calls / errors / duration / dollars |
| `GET /api/predict/outcome` | historical pass rate over recorded benchmark attempts |
| `GET /api/labels/correlation` | per-label figures over turns that have BOTH a judge label and archived trace text |
| `GET /api/labels/{label}/traces` | the archived text of the turns a label fired on |

**These are base rates, not fitted models.** There is no trained
estimator, no feature engineering and no accuracy claim, because the
store holds no held-out per-session outcome to validate one against. A
regression wearing a confidence interval would look more authoritative
and be worth less. Every payload says so in its `basis` field.

**Every estimate carries its sample size and is withheld below a floor**
(`predict.MIN_OBSERVATIONS`, 5). A median over two sessions is not an
estimate; the count is still reported, so an absent figure is explained
rather than merely missing. Rates stay `null` rather than becoming
`0.0` — "no data" is not "never happened". Percentiles are nearest-rank
(`ceil(fraction * n)`), so a p90 names a real observation at or above
that fraction rather than one below it.

**Cost uses only sessions whose pricing is COMPLETE.** A session with
some priced turns and some unpriced price-eligible ones has a partial
total, and a median over partial totals understates real spend while
looking like a real figure. Eligibility is having a model — the rule
`cost.compute_turn_cost` applies — and `cost_usd_coverage` reports how
many sessions were complete out of how many had any priced turn, so the
exclusion is visible rather than silently shrinking the sample.

**Correlation counts turns, not label rows.** `heuristic_label` is
UNIQUE(turn_id, rubric_name), so a turn judged under two rubrics has two
rows; counting rows would double the coverage figures and let a label
cross the support floor on a single turn judged twice. Pass
`rubric_name` to narrow to one judge's view; unset, a turn counts once
and is true if any rubric said so.

**Coverage is part of the correlation payload.** The archive is opt-in
per project and the judge runs separately, so most stores have labels
without traces, traces without labels, or neither. `coverage` reports
labelled turns, archived turns, and the intersection, so an empty
correlation is explained instead of looking like a finding.

Labels join traces on `(session, sequence_num)`, **not** on
`heuristic_label.turn_id`: re-ingest deletes and reinserts turn rows with
fresh ids, so a stored turn id is not stable across runs while the
(session, turn-number) pair is. `{label}` is validated against the rubric
before it reaches SQL — it is interpolated as an identifier, so an
unchecked value would be an injection point; an unknown label is a 404.
