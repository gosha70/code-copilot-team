# Harness Studio

Next.js + Tailwind + Cytoscape UI for the Copilot Session Analytics pipeline
(CCT issue #63). Pure presentation — it never touches a database directly; all
reads go through the FastAPI backend on `127.0.0.1`.

## Run

```bash
# 1. Start the API (and this Studio) from the repo root:
./scripts/session-analytics serve            # API :8765 + Studio :3000

# …or run the Studio standalone against an already-running API:
cd studio
npm install
NEXT_PUBLIC_API_BASE=http://127.0.0.1:8765 npm run dev
```

## Tabs

| Tab | Contents |
|-----|----------|
| **Overview** | Session/turn/tool/error counters, sessions-by-copilot & by-day, tool usage, sentiment distribution. |
| **Sessions** | Searchable session table → detail. |
| **Session Detail** | **Insights** (turn timeline + heuristic badges), **Agent Tuning** (assessment + copy-ready config), **Prompt Coaching** (per-user-turn issues). |
| **Knowledge Graph** | Cytoscape explorer (tap-to-expand), node counts, read-only Cypher IDE with templates. |
| **Analysis pipeline** | The 5-step pipeline wizard; triggers the LLM-Judge step. |
| **Routing** | Shadow-mode routing analysis (E2/E3 of #109). **Calibration panel**: the five §12 gates with per-gate `pass`/`fail`/`insufficient_data`, measured value, operator threshold and openable evidence locators; the overall verdict; an explicit stale banner whose figures render struck-through and labelled void, not merely old; and the evaluation aggregates — with `agreement` beside the verdicts, because no gate consumes it and it is the only number separating a useful recommender from a safe-but-inert one. **Evidence sets**: valid, `invalid_evidence` with sanitized code, explanatory empty state. **Set detail**: the report's arms/metric-vector/cost/per-task figures, Pareto frontier or its withholding reason, and per-task shadow recommendations — actual-vs-suggested with explicit divergence, three visually distinct outcomes (`insufficient_data` is "cannot conclude", never rendered like `no_change_recommended`), confidence grade + full basis, and followable evidence locators that open their referenced artifact coordinate in place — each with a **shadow kNN section beside it** (never in place of it) whose neighbours open their own evidence, including in other sets. Read-only: nothing feeds back into live routing. |
| **LLMs** | The LLM catalog's targets (#400): each one's launch state and reason, the launch `cct harness explain` describes, the id-only command to copy (`cct harness start <harness> --llm <target>`), and a form for its non-secret fields — names, models and their descriptions, a binding's tuning keys — saved through `cct llm edit`, which validates first and changes only the edited lines. Studio never starts a harness. |
| **Runs** | Auto-build runs read from their ledgers (`GET /api/runs`), each card with its status, phases, cost against the caps, and the control that records the human verdict on its PR. The summary and each card also say how many phases that reported done the ledger contradicts, as two counts and a percentage (`completion_claims`, the first of issue #649's two parts). A phase reported done when its build session handed over its work without the `AUTO-BUILD-INCOMPLETE:` line. Two checks are in the rate, the first test run and the files the task rows name; the first review round is shown beside it, since a FAIL there can stand on a finding of any kind and is not proof of unfinished work. A check that was not recorded is unknown and keeps the phase out of the rate, and the figure is a floor. See `docs/session-analytics-cookbook.md`, section 8.6. **Review →** opens the run's review page, `/runs/<key>` (`GET /api/runs/<key>/review`, issue #532): where the run is and both staleness rules, what it waits for (the recorded human actions, the `/review-decide` choices, the sign-off line, the resume command, all as text to copy), the phases since the last human checkpoint with their changed files and the reviewer's findings labelled as the reviewer model's, every gate in one of seven states (`passed`, `failed`, `parked`, `bypassed`, `inconclusive`, `missing`, `stale`; a bypass never reads as passed), and the run's evidence files, whose text opens on a click (`GET /api/runs/<key>/evidence/<id>`). The page only reads: it has no approve, retry, resume or verdict control and enforces nothing. See `docs/auto-build.md`, "The Review View". |
| **Agents** | Discover / upload / manage agent configs. |
| **Settings** | Data sources + Test Connection, LLM-Judge config, source roots. |

The raw DSN is never sent to the browser — `/api/settings` returns the DSN's
dialect rather than the raw DSN (alongside other sanitized settings). The
Routing tab never sees the configured evidence roots or server-side set
paths: roots surface as `{configured, root_count}`, sets are addressed by
opaque content id, and decision-bearing figures — gate measurements
included — render in round-trip precision, never display-rounded (a
1e-8 rate must not read as a clean `0.0000`). The Calibration panel
shows policy *digests*, never the configured calibration root or
either policy-source path. (Path-shaped text *inside* published
evidence content renders as written, home prefix collapsed at publication.)
