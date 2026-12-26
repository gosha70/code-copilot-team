// Typed client for the session-analytics FastAPI backend.
// The Studio is pure presentation — it never touches a DB directly.

import type { LineageView } from "@/lib/lineageView";

export const BASE =
  process.env.NEXT_PUBLIC_API_BASE || "http://127.0.0.1:8765";

async function get<T>(path: string): Promise<T> {
  const r = await fetch(`${BASE}${path}`, { cache: "no-store" });
  if (!r.ok) throw new Error(`GET ${path} → ${r.status}`);
  return r.json();
}

// #293 FR-C: the clusters/similar endpoints answer a missing
// prerequisite with 503 AND a {error, prerequisite, guidance} body. The
// plain `get` above discards that body — it throws a message carrying
// only the status — which would force the page to infer the state from
// text. This variant PRESERVES the body so the mapping stays explicit.
export interface ApiFailure {
  ok: false;
  status: number;
  detail?: { error: string; prerequisite: string; guidance: string };
  message: string;
}

export type ApiOutcome<T> = { ok: true; report: T } | ApiFailure;

async function getOrFailure<T>(path: string): Promise<ApiOutcome<T>> {
  let r: Response;
  try {
    r = await fetch(`${BASE}${path}`, { cache: "no-store" });
  } catch (e) {
    return { ok: false, status: 0, message: String(e) };
  }
  if (r.ok) return { ok: true, report: (await r.json()) as T };
  let detail: ApiFailure["detail"];
  try {
    const body = await r.json();
    // FastAPI wraps HTTPException detail; only a fully-shaped
    // prerequisite counts, so a partial body cannot masquerade as one.
    const d = body?.detail;
    if (d && typeof d === "object" && "prerequisite" in d) detail = d;
  } catch {
    // non-JSON error body: fall through to the plain failure
  }
  return {
    ok: false,
    status: r.status,
    detail,
    message: `GET ${path} → ${r.status}`,
  };
}

// Same body-preserving discipline for POSTs whose failure carries a
// prerequisite (the session-analysis run: an unreachable judge is a
// 503 with guidance the page must show verbatim).
async function postOrFailure<T>(
  path: string,
  body: unknown,
): Promise<ApiOutcome<T>> {
  let r: Response;
  try {
    r = await fetch(`${BASE}${path}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
  } catch (e) {
    return { ok: false, status: 0, message: String(e) };
  }
  if (r.ok) return { ok: true, report: (await r.json()) as T };
  let detail: ApiFailure["detail"];
  let message = `POST ${path} → ${r.status}`;
  try {
    const parsed = await r.json();
    const d = parsed?.detail;
    if (d && typeof d === "object" && "prerequisite" in d) detail = d;
    else if (typeof d === "string") message = d;
  } catch {
    // non-JSON error body: keep the status-only message
  }
  return { ok: false, status: r.status, detail, message };
}

async function post<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`POST ${path} → ${r.status}`);
  return r.json();
}

async function put<T>(path: string, body: unknown): Promise<T> {
  const r = await fetch(`${BASE}${path}`, {
    method: "PUT",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
  });
  if (!r.ok) throw new Error(`PUT ${path} → ${r.status}`);
  return r.json();
}

export interface ConfigField {
  key: string;
  value: string;
  secret: boolean;
  has_value: boolean;
}

export interface ConfigResponse {
  /** The store the running server is ACTUALLY reading. */
  effective_dsn?: string;
  /** True when a --db flag overrides what .env says. */
  dsn_overridden?: boolean;
  /** The .env still names the store with the pre-rename key CCT_SA_DSN. */
  legacy_db_key?: boolean;
  // True when the tool can actually be USED — a reachable store holding
  // sessions — not merely when a .env file exists. See readiness below
  // for which half is missing.
  configured: boolean;
  readiness?: {
    store_reachable: boolean;
    sessions: number;
    env_file_present: boolean;
  };
  fields: ConfigField[];
  judge_default: string;
  judge_backends: string[];
  embedding_backends: string[];
  redaction_modes: string[];
}

// ── shapes (mirror the API JSON) ─────────────────────────────────────
export interface DashboardKpis {
  totals: {
    sessions: number;
    turns: number;
    tool_calls: number;
    errors: number;
    avg_duration_seconds: number;
    /** Averaged over the sessions with a figure at the configured idle
     *  cutoff; null when none has one. */
    avg_active_seconds?: number | null;
    /** How many sessions the active average is over. */
    active_sessions?: number;
    active_cutoff_seconds?: number;
    total_cost_usd: number;
    cost_per_session: number;
    priced_sessions: number;
    /** Sessions the noise rule left out of every figure above (#307). */
    excluded_noise: number;
  };
  by_copilot: { copilot: string; sessions: number; errors: number }[];
  by_day: { day: string; sessions: number }[];
  tool_usage: { tool: string; count: number; errors: number }[];
  sentiment_distribution: { sentiment: string; count: number }[];
}

export interface CostByOutcome {
  by_phase: { phase: string; cost_usd: number; sessions: number }[];
  by_sentiment: { sentiment: string; cost_usd: number; turns: number }[];
}

// ── #307 Studio Phase 2: numbers a person can trust ─────────────────
export interface LatencySummary {
  measured_turns: number;
  p50: number | null;
  p90: number | null;
  max: number | null;
}
export interface DashboardLatency extends LatencySummary {
  sessions: number;
  by_copilot: ({ copilot: string } & LatencySummary)[];
  basis: string;
}
/** Columns the sessions list can be ordered by (the grid's headers);
 *  the server's closed map — anything else is a 400. */
export type SessionSort =
  | "id"
  | "started_at"
  | "copilot"
  | "project_path"
  | "model"
  | "turn_count"
  | "tool_call_count"
  | "error_count"
  | "cost_usd"
  | "duration_seconds"
  | "active_seconds"
  | "favorite"
  | "todo"
  | "analyzed";

// ── the Graph page ─────────────────────────────────────────────────
export interface SessionNeighbourhood {
  kind: "session";
  centre: {
    id: number;
    session_key: string;
    project_path: string | null;
    model: string | null;
    turn_count: number;
    tool_call_count: number;
    error_count: number;
    started_at: string | null;
    copilot: string;
  };
  /** One-hop context, each with the relationship that links it. */
  context: { rel: string; label: string; key: string }[];
  tools: { tool: string; calls: number; errors: number }[];
  errors: { tool: string; error_type: string; count: number }[];
  files: { path: string; accesses: number; access_types: string[] }[];
  similar: {
    session_key: string;
    id: number | null;
    score: number;
    project_path: string | null;
    model: string | null;
    turn_count: number;
  }[];
  /** What the capped lists left out: the page says "12 of 31 files". */
  totals: { tools: number; files: number; similar: number; errors: number };
  limits: { tools: number; files: number; similar: number };
  relationships: Record<string, string>;
}

export interface ProjectNeighbourhood {
  kind: "project";
  project_path: string;
  sessions: {
    session_key: string;
    id: number | null;
    model: string | null;
    turn_count: number;
    error_count: number;
    started_at: string | null;
  }[];
  similar_edges: { source: string; target: string; score: number }[];
  models: { model: string; sessions: number }[];
  tools: { tool: string; calls: number; sessions: number }[];
  files: { path: string; sessions: number; accesses: number }[];
  totals: { sessions: number; tools: number; files: number };
  limits: { sessions: number; tools: number; files: number };
  relationships: Record<string, string>;
}

/** One row per CALL of the tool (a turn can call it several times);
 *  `turns` is how many distinct turns those calls sit in. */
export interface ToolTurns {
  session_id: number;
  tool: string;
  calls: { call_key: string; sequence_num: number; is_error: boolean; error_types: string[] }[];
  turns: number;
}

export interface FileSessions {
  path: string;
  sessions: {
    session_key: string;
    id: number | null;
    project_path: string | null;
    model: string | null;
    started_at: string | null;
    accesses: number;
    access_types: string[];
  }[];
  total: number;
  limit: number;
}

export interface CatalogueEntry {
  id: string;
  intent: "search" | "detail" | "pattern";
  name: string;
  question: string;
  params: { name: string; type: "session" | "project" | "text"; required: boolean; label: string }[];
  render: "table" | "bar" | "graph";
}

export interface GraphElements {
  nodes: { id: string; label: string; key: string; props: Record<string, unknown> }[];
  edges: { source: string; target: string; rel: string; props: Record<string, unknown> }[];
}

export interface CatalogueResult {
  id: string;
  name: string;
  question: string;
  render: "table" | "bar" | "graph";
  columns: string[];
  params: Record<string, string>;
  rows: Record<string, unknown>[];
  elements?: GraphElements;
}

export interface SessionsResponse {
  sessions: SessionRow[];
  /** How many the filters match before limit and offset. */
  total: number;
  limit: number;
  offset: number;
  /** How many the same filters would add with include_noise. */
  excluded_noise: number;
  include_noise: boolean;
  /** The idle cutoff every row's active time is read at, whether or not
   *  this page has a figure. */
  active_cutoff_seconds?: number;
  sort: SessionSort;
  order: "asc" | "desc";
  /** The values the filters can take, over the same population as the
   *  list (#371 A2); blanks omitted. */
  facets: SessionFacets;
}

/** One dimension of the harness stamp, or a named group (#371 A4b). */
export interface HarnessRow {
  /** "value" for a real value of the chosen dimension, else the named
   *  group: mixed | absent | unstamped. Read this, never the string in
   *  `value`, which may itself spell a group's name. */
  kind: string;
  /** The dimension's value; null for a named group. */
  value: string | null;
  /** True for `mixed`, `absent` and `unstamped` — not a version. */
  is_group: boolean;
  sessions: number;
  turns: number;
  median_turns: number | null;
  median_tool_calls: number | null;
  errors: number;
  errors_per_100_turns: number | null;
  /** Null when no session in the row has a priced turn — never 0. */
  cost_usd: number | null;
  priced_turns: number;
  priceable_turns: number;
  first_seen: string | null;
  last_seen: string | null;
  /** Judge figures: null (not zero) when the row carries no labels. */
  avg_interaction_quality: number | null;
  rework_rate: number | null;
  correction_rate: number | null;
  sessions_judged: number;
  labeled_turns: number;
  /** Expectation outcomes attributed at RUN grain (#371 A5): a run
   *  counts here only when every session it discovered is linked and
   *  all of them fall in this row. `expectation_rate` is exactly
   *  met/evaluated and is null — never 0 — when nothing was evaluated;
   *  unknown and unevaluated are in neither side of it. */
  expectations_met: number;
  expectations_evaluated: number;
  expectations_unknown: number;
  expectations_unevaluated: number;
  runs_with_expectations: number;
  /** Distinct resolved sessions, not association rows. */
  sessions_with_expectations: number;
  expectation_rate: number | null;
}

export interface HarnessAggregates {
  by: string;
  dimensions: string[];
  rows: HarnessRow[];
  /** Runs that belong to NO row, reported at the top level because an
   *  excluded run cannot be shown inside one (#371 A5). */
  runs_spanning_groups: number;
  runs_with_unmatched_sessions: number;
  /** One comparable value or none: not a comparison, and it says so. */
  single_group: boolean;
  comparable_values: number;
  basis: string;
}

export interface SessionFacets {
  developers: string[];
  models: string[];
  tools: string[];
  labels: string[];
  /** Per harness dimension, the values present (#371 A4b). A value
   *  carried only by mixed sessions is left out, because filtering by it
   *  would return nothing. */
  harness: Record<string, string[]>;
}

/** The sessions list's filters (#371 A2). Every field is optional; an
 *  empty string or null means "not filtered". They combine with AND. */
export interface SessionFilters {
  query?: string;
  copilot?: string;
  date_from?: string;
  /** A date names the whole day, inclusive. */
  date_to?: string;
  tag?: string;
  developer?: string;
  model?: string;
  tool?: string;
  /** Against the priced subtotal; a session with no priced turn matches neither bound. */
  min_cost?: number | null;
  max_cost?: number | null;
  /** One of facets.labels: the packaged rubric marked it true on at least one turn. */
  label?: string;
  /** #371 A4b, a closed value: `mixed`, `unstamped`, `absent:<dimension>`
   *  or `<dimension>:<value>`. */
  harness?: string;
}

export interface SearchHit {
  session_ref: number;
  session_id: string;
  sequence_num: number;
  snippet: string;
  project_path: string | null;
  copilot: string;
  redaction_mode: string | null;
}

export interface SearchResponse {
  query: string;
  results: SearchHit[];
  /** What the archive holds, so "no match" and "nothing archived" differ. */
  coverage: { eligible_sessions: number; archived_sessions: number; archived_turns: number };
}
export interface RecentError {
  error_type: string;
  tool_name: string | null;
  message: string | null;
  copilot: string;
  project_path: string | null;
}
export interface LabelDistribution {
  labels: { label: string; true: number; total: number }[];
}
export interface EffortSummary {
  observations: number;
  sufficient: boolean;
  median: number | null;
  p90: number | null;
  max: number | null;
}
export interface EffortEstimate {
  scope: string;
  sessions: number;
  turns: EffortSummary;
  tool_calls: EffortSummary;
  errors: EffortSummary;
  duration_seconds: EffortSummary;
  cost_usd: EffortSummary;
  cost_usd_coverage: {
    sessions_with_any_priced_turn: number;
    sessions_fully_priced: number;
    sessions_with_priceable_turns: number;
  };
  min_observations: number;
  basis: string;
}
export interface OutcomePrediction {
  projects: {
    project_path: string | null;
    attempts: number;
    by_result: Record<string, number>;
    predicted_pass_rate: number | null;
    sufficient: boolean;
  }[];
  sessions_total: number;
  sessions_with_outcome: number;
  min_observations: number;
  basis: string;
}
export interface LabelCorrelation {
  coverage: {
    labelled_turns: number;
    archived_turns: number;
    labelled_turns_with_trace: number;
  };
  labels: {
    label: string;
    correlated_turns: number;
    true_count: number;
    true_rate: number | null;
    avg_trace_chars: number | null;
    avg_interaction_quality: number | null;
    sufficient: boolean;
  }[];
  rubric_name: string | null;
  min_support: number;
  sufficient_labels: number;
}
export interface LabelTrace {
  copilot: string;
  session_id: string;
  project_path: string | null;
  sequence_num: number;
  role: string;
  redaction_mode: string;
  snippet: string;
  sentiment: string | null;
  /** copilot_session.id — links to /sessions/{session_ref}#turn-N. */
  session_ref: number;
}
export interface PhaseProcessReport {
  projects: {
    project_path: string;
    has_workflow_history: boolean;
    features: {
      feature_id: string;
      entries: number;
      phases_seen: string[];
      oscillations: number;
      rework_cycles: number;
      review_observed: boolean;
      occupancy_seconds: { phase: string; seconds: number }[];
    }[];
    history_may_be_truncated: boolean;
  }[];
  projects_with_history: number;
  retention_cap: number;
  any_history_may_be_truncated: boolean;
  absence_note: string;
  source_root_configured: boolean;
}
// ── #309 Learn center ─────────────────────────────────────────────────
export interface DocEntry {
  slug: string;
  /** Repo-relative POSIX path — the client resolves cross-doc links against it. */
  path: string;
  section: string;
  kind: "doc" | "wiki" | "skill" | "agent";
  title: string;
  description: string;
  page_type: string | null;
  generated: boolean;
}
export interface DocSection {
  id: string;
  title: string;
  kind: DocEntry["kind"];
  entries: DocEntry[];
}
export interface DocsIndex {
  sections: DocSection[];
  intents: { id: string; title: string; blurb: string; slug: string }[];
  /** finding category / lever → slug, or "section:<id>". */
  finding_links: Record<string, string>;
  repo_url: string;
  repo_branch: string;
  image_route: string;
}
export interface DocPayload extends DocEntry {
  frontmatter: Record<string, string>;
  body: string;
}
export interface GraphExpand {
  label: string;
  neighbors: { label: string; node: Record<string, unknown> }[];
}

/** The three tags on a session: two set by hand, one derived from the
 *  per-session analyses (how many of the kinds have a parsed result). */
export interface SessionTagsInfo {
  favorite: boolean;
  todo: boolean;
  analyzed_kinds: number;
  analysis_kinds_total: number;
}

/** Whether the session's cost figure is all of its cost: priced turns
 *  out of the turns that could be priced (those with a model). */
export interface CostCoverage {
  priced_turns: number;
  priceable_turns: number;
  complete: boolean;
}

export interface SessionRow {
  id: number;
  tags: SessionTagsInfo;
  cost_coverage: CostCoverage;
  copilot: string;
  session_id: string;
  project_path: string | null;
  model: string | null;
  turn_count: number;
  tool_call_count: number;
  error_count: number;
  started_at: string | null;
  ended_at?: string | null;
  duration_seconds?: number | null;
  /** Each gap between turns capped at the idle cutoff, summed; null when
   *  no figure is stored at the configured cutoff (never 0 for unknown). */
  active_seconds?: number | null;
  active_cutoff_seconds?: number | null;
  cost_usd: number | null;
  /** The harness stamp (#371 A4): captured at SessionStart, joined at
   *  ingest. All five null = unstamped; `harness_mixed` null when
   *  unstamped, true when a later stamp or CLI version differed. */
  cli_version: string | null;
  cct_version: string | null;
  cct_sha: string | null;
  instructions_digest: string | null;
  providers_digest: string | null;
  harness_mixed: boolean | null;
}

export interface TurnRow {
  sequence_num: number;
  role: string;
  content_preview: string | null;
  /** Full archived text when the project opted into trace_archive; null
   *  when there is no archive row (distinct from an empty turn). */
  content: string | null;
  archived: boolean;
  timestamp: string | null;
  /** Seconds since the previous turn; null for the first turn or when a
   *  timestamp is missing. */
  latency_seconds: number | null;
  has_tool_use: boolean;
  slash_command: string | null;
  sentiment: string | null;
  interaction_quality: number | null;
  user_corrects_agent: boolean | null;
  rework_detected: boolean | null;
  /** A subagent's turn (#371 A1). `parent_sequence` is the turn whose
   *  uuid this turn's parent_uuid names; null when that turn is not in
   *  this session (an orphan, shown at top level and marked). */
  is_sidechain: boolean;
  parent_sequence: number | null;
  /** Every tool call the turn issued, in order; [] when none. */
  tool_calls: ToolCallRow[];
  /** Current feedback on this turn (#371 A3); [] when none. */
  feedback: FeedbackRow[];
}

export interface ToolCallRow {
  sequence_num: number;
  tool_name: string;
  tool_name_raw: string | null;
  /** Redacted at ingest; a preview, never the body. */
  input_preview: string | null;
  /** False when no result was recorded (the session ended mid-call);
   *  the result fields are then all null. */
  has_result: boolean;
  status: string | null;
  is_error: boolean | null;
  output_length: number | null;
  error_message: string | null;
  completed_at: string | null;
  /** Seconds from the issuing turn to the result record; null when either
   *  stamp is missing or malformed or the clock went backwards. */
  duration_seconds: number | null;
  files: { file_path: string; access_type: string | null }[];
  /** Current feedback on this call (#371 A3); [] when none. */
  feedback: FeedbackRow[];
}

// ── feedback (#371 A3) ────────────────────────────────────────────────
/** One named, typed judgement on a session, a turn or a tool call. The
 *  target is `(sequence_num, tool_sequence_num)`: both null is the
 *  session. History is kept by supersession: a replaced row stays and
 *  `superseded_by` names its replacement; a current row has none. */
export interface FeedbackRow {
  id: number;
  session_id: number;
  sequence_num: number | null;
  tool_sequence_num: number | null;
  name: string;
  value: boolean | number | string;
  rationale: string | null;
  source_type: "human" | "judge" | "code";
  /** The developer (human), the judge and model, or the script. */
  source_id: string;
  supersedes: number | null;
  superseded_by: number | null;
  created_at: string;
}

/** What a person sends; the server names the source. */
export interface FeedbackWrite {
  name: string;
  value: boolean | number | string;
  rationale?: string | null;
  sequence_num?: number | null;
  tool_sequence_num?: number | null;
  supersedes?: number | null;
}

export interface SessionLatency {
  measured_turns: number;
  p50: number;
  p90: number;
  max: number;
  slowest: { sequence_num: number; seconds: number }[];
}

export interface SessionDetail extends SessionRow {
  /** What the active-time figure rests on: gaps measured, gaps skipped
   *  because a turn had no timestamp, and gaps skipped because a turn's
   *  timestamp was earlier than the one before. Null with no stored figure. */
  active_gaps_measured?: number | null;
  active_gaps_unstamped?: number | null;
  active_gaps_negative?: number | null;
  turns: TurnRow[];
  /** Current session-level feedback (#371 A3). */
  feedback: FeedbackRow[];
  tool_usage: { tool: string; count: number }[];
  errors: { error_type: string; tool_name: string; message: string }[];
  /** Over assistant turns only; null when no turn carries a timestamp. */
  latency: SessionLatency | null;
}

// ── session-level analysis (#65 Phase 1) ──────────────────────────────
export type AnalysisKind = "tuning" | "coaching" | "efficiency";
export const ANALYSIS_KINDS: AnalysisKind[] = [
  "tuning",
  "coaching",
  "efficiency",
];

export interface TuningFinding {
  category:
    "steering" | "permissions" | "hooks" | "skills" | "model" | "workflow";
  severity: "high" | "medium" | "low";
  title: string;
  evidence_turns: number[];
  explanation: string;
  recommendation: string;
  /** file_found is the project check on the suggested path: true when it
   *  exists, false when it does not, null when the project is unavailable
   *  so the path could not be checked. */
  config_change: { file: string; diff: string; file_found?: boolean | null } | null;
}
export interface CoachingPrompt {
  turn: number | null;
  original: string;
  issue: string;
  improved: string;
}
export interface Inefficiency {
  title: string;
  evidence_turns: number[];
  wasted_turns: number | null;
  wasted_seconds: number | null;
  lever: "SCRIPT" | "HOOK" | "SKILL" | "STEERING";
  /** A starter may be a new file: true when it exists or its directory
   *  does, false when neither does, null when the project is unavailable. */
  starter: { file: string; content: string; file_found?: boolean | null } | null;
}
export interface AnalysisResult {
  summary: string;
  findings?: TuningFinding[];
  overall_score?: number | null;
  prompts?: CoachingPrompt[];
  patterns?: string[];
  inefficiencies?: Inefficiency[];
  /** Items the model offered that the contract dropped (bad enum, blank
   *  coaching row, repeat). An empty list with dropped > 0 is not "clean". */
  dropped_items?: number;
}
export interface AnalysisRow {
  kind: AnalysisKind;
  judge_id: string;
  judge_model: string;
  prompt_version: string;
  transcript_source: "archive" | "preview" | "mixed";
  transcript_chars: number;
  truncated: boolean;
  parse_status: string;
  result: AnalysisResult | null;
  error: string | null;
  created_at: string;
  /** A failed re-run: the earlier parsed result is still stored. */
  kept_previous?: boolean;
}
export interface SessionAnalysisResponse {
  judge: string;
  archive: { archived_turns: number; turns: number };
  kinds: Record<AnalysisKind, AnalysisRow | null>;
  titles: Record<AnalysisKind, string>;
}

export interface GraphCounts {
  node_counts: Record<string, number>;
  tool_failures: { tool: string; invocations: number; errors: number }[];
}

export interface ProjectRedactionRow {
  project_path: string;
  session_count: number;
  redaction_modes: Record<string, number>;
  effective_redaction_mode: string;
}

// E9 (#96): GET /api/dashboard/benchmark — correlation coverage (#91) +
// by-result outcome comparison (#92). Mirrors the server payload exactly;
// the Studio never re-derives these figures client-side.
export interface BenchmarkResultRow {
  result: string;
  attempts: number;
  linked_sessions: number;
  total_cost_usd: number;
  avg_duration_seconds: number;
}

export interface BenchmarkRunsRoot {
  path: string;
  configured: boolean;
  is_dir: boolean;
}

export interface BenchmarkSummary {
  sessions_total: number;
  sessions_linked: number;
  sessions_unlinked: number;
  distinct_benchmark_attempts: number;
  by_result: BenchmarkResultRow[];
  /** Where "Link benchmark runs" reads from (Settings → Benchmarks). */
  runs_root: BenchmarkRunsRoot;
  /** The link step's job, so the page can show a run in flight. */
  link_job: {
    state: "idle" | "running" | "done" | "failed";
    message?: string;
    skipped?: boolean;
    seconds?: number;
    progress?: Record<string, number>;
  };
}

// routing-shadow (#261): shadow-mode routing evidence. The Studio renders
// E1 evidence sets and derived recommendations READ-ONLY — nothing here
// carries execution authority, and every figure the API serves is bound to
// its artifact source server-side. Shapes mirror the server payloads
// exactly; the Studio never re-derives a figure client-side.
export interface RoutingEvidenceSettings {
  configured: boolean;
  root_count: number;
}

/** The runtime routing registry (~/.cct/routing.toml),
 *  summarised read-only. Credentials, endpoints and any field outside the
 *  server's whitelist never reach the browser. */
export interface RoutingRegistryProfile {
  id: string;
  backend: string | null;
  provider: string | null;
  model: string | null;
  capability_tier: string | null;
  priority: number | null;
  roles: string[];
  quota_pool: string | null;
  data_policy: string | null;
  // #400 S10: a profile that names an LLM catalog target; its backend,
  // provider, model and data_policy then come from the catalog.
  llm?: string | null;
  binding?: string | null;
}

export interface RoutingRegistryPayload {
  path: string;
  configured: boolean;
  valid: boolean;
  error: string | null;
  schema_version: number | null;
  policy: {
    enabled: boolean | null;
    preferred_profile: string | null;
    failback: string | null;
  } | null;
  route_classes: Record<string, string[]>;
  profiles: RoutingRegistryProfile[];
}

// #400 S9: the LLM catalog, as the cct command line reports it.
export interface LlmField {
  path: string;
  type: "string" | "integer" | "boolean" | "array";
  value: string | number | boolean | string[] | null;
  required: boolean;
  choices?: string[];
}

export interface LlmTarget {
  target: string;
  llm: string;
  binding: string;
  harness: string;
  model: string;
  endpoint: string | null;
  credential: { mode: string; name: string | null; set: boolean | null } | null;
  state: string | null;
  reason: string | null;
  launch_state: string;
  launch_reason: string | null;
}

export interface LlmCompatTarget {
  target: string;
  harness: string;
  state: string;
  reason: string | null;
}

export interface LlmCatalogView {
  catalog: string | null;
  exists: boolean;
  error: string | null;
  sha256: string | null;
  valid: boolean;
  fields: LlmField[];
  targets: LlmTarget[];
  compatibility: LlmCompatTarget[];
  rule_version: number | null;
}

export interface LlmExplain {
  executable: string;
  argv: string[];
  env_names: { name: string; set: boolean; from: string | null }[];
  env_clear: string[];
  identity: {
    harness: string;
    llm: string;
    binding: string;
    provider: string;
    provider_kind: string;
    endpoint: string | null;
    protocol: string | null;
    model: string;
  } | null;
  launch_state: string | null;
  launch_reason: string | null;
  refusal: { state: string; reason: string } | null;
}

/** A target an edit changed: its test no longer applies (S9 review). */
export interface LlmEditAffected {
  target: string;
  harness: string;
  changed: ("launch_identity" | "options")[];
}

export interface LlmEditResult {
  catalog: string;
  sha256?: string;
  edited?: { path: string; value: string | null }[];
  affected?: LlmEditAffected[];
  error?: string;
  violations?: string[];
}

export interface LlmEditOutcome {
  status: number;
  result: LlmEditResult | null;
  message: string;
}

/** POST /api/llm/edit, keeping cct llm edit's own answer on a refusal
 *  (409: the catalog changed; 422: refused, with its violations), which
 *  the shared helpers would drop. */
async function llmEditRequest(
  sha256: string,
  edits: { path: string; value: string | null }[],
): Promise<LlmEditOutcome> {
  let r: Response;
  try {
    r = await fetch(`${BASE}/api/llm/edit`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ sha256, edits }),
    });
  } catch (e) {
    return { status: 0, result: null, message: String(e) };
  }
  let body: unknown = null;
  try {
    body = await r.json();
  } catch {
    // no JSON body: the status alone says what happened
  }
  if (r.ok) return { status: r.status, result: body as LlmEditResult, message: "" };
  const doc = body && typeof body === "object" && "error" in body ? (body as LlmEditResult) : null;
  const detail = body && typeof body === "object" ? (body as { detail?: unknown }).detail : undefined;
  const message =
    doc?.error ?? (typeof detail === "string" ? detail : `POST /api/llm/edit → ${r.status}`);
  return { status: r.status, result: doc, message };
}

export interface RoutingEvidenceSetSummary {
  state: "valid";
  set_id: string;
  registry_digest: string;
  preset_digest: string;
  task_set_revision: string;
  // E1 permits a null toolchain identity (report/manifest schemas both
  // declare ["string","null"]) — consumers must render it, not crash.
  toolchain_digest: string | null;
  tasks: string[];
  arms: string[];
  pareto_status: string | null;
  record_count: number;
}

// A SET-level invalid_evidence state: rendered, never skipped. `label` is
// the directory basename and `detail` is sanitized server-side — neither
// ever carries a filesystem path.
export interface RoutingInvalidEvidenceSet {
  state: "invalid_evidence";
  label: string;
  code: string;
  artifact: string;
  detail: string;
}

export type RoutingEvidenceEntry =
  RoutingEvidenceSetSummary | RoutingInvalidEvidenceSet;

export interface RoutingPerTrialFigures {
  trial: number;
  quality: number | null;
  cost: number | null;
}

export interface RoutingTaskFigures {
  quality: number | null;
  cost: number | null;
  per_trial: RoutingPerTrialFigures[];
}

export interface RoutingArm {
  quality: number | null;
  metrics: Record<string, number | string | null>;
  cost: { value: number | null; status: string; reason: string | null };
  insufficient: Record<string, string>;
  selections: Record<string, string | Record<string, string>>;
  tasks: Record<string, RoutingTaskFigures>;
}

export type RoutingPareto =
  | { status: "ok"; frontier: { arm: string; quality: number; cost: number }[] }
  | { status: "insufficient_evidence"; reason: string };

export interface RoutingReport {
  schema_version: number;
  quality_fn: string;
  components_included: string[];
  cost_basis: string;
  preset_digest: string;
  fingerprint: {
    registry_digest: string;
    preset_digest: string;
    execution_identity: unknown[];
    task_set_revision: string;
    toolchain_digest: string | null;
  };
  source_artifacts: {
    routing_runs_sha256: string;
    outcome_matrix_sha256: string;
  };
  arms: Record<string, RoutingArm>;
  pareto: RoutingPareto;
}

export interface RoutingEvidenceDetail {
  set_id: string;
  report: RoutingReport;
  record_count: number;
}

export interface RoutingFigureSource {
  artifact: "report";
  pointer: string;
}

export interface RoutingDeltaSource {
  operation: "subtract";
  lhs: RoutingFigureSource;
  rhs: RoutingFigureSource;
}

// The closed locator vocabulary (recommendation.schema.json): record
// indices into routing-runs, arm-by-task report figures, or matrix cell
// coordinates. No shape is ever a filesystem path.
export type RoutingEvidenceLocator =
  | { record: number; decision?: number }
  | { arm: string; task: string }
  | { cell: { task: string; profile: string; trial: number } };

export type RoutingOutcome =
  "switch_profile" | "no_change_recommended" | "insufficient_data";

export interface RoutingRecommendation {
  schema_version: 1;
  evidence_set_id: string;
  task_id: string;
  actual: {
    per_trial: {
      trial: number;
      chain: string[];
      delegated: boolean;
      reconciled: boolean;
    }[];
  };
  suggested: {
    arm: "always_best" | "always_cheapest";
    profile_id: string;
  } | null;
  oracle_ceiling: {
    quality: number | null;
    cost: number | null;
    sources: {
      quality: RoutingFigureSource | null;
      cost: RoutingFigureSource | null;
    };
  };
  divergence: Record<
    string,
    {
      quality_delta: number | null;
      cost_delta: number | null;
      cost_basis: string;
      sources: {
        quality_delta: RoutingDeltaSource | null;
        cost_delta: RoutingDeltaSource | null;
      };
    }
  >;
  outcome: RoutingOutcome;
  confidence: {
    grade: "high" | "moderate" | "low";
    basis: {
      trials: number;
      agreement: number | null;
      components_included: string[];
      insufficiency_refs: string[];
      unevaluated_trials?: number[];
    };
  };
  evidence_refs: {
    evidence_set_id: string;
    artifact: string;
    locator: RoutingEvidenceLocator;
  }[];
}

// The closed read-only artifact surface (T4 round-2): every locator is
// followable — each validated artifact serves verbatim, addressed only by
// set id and the closed artifact name, never a path.
export type RoutingArtifactName = "report" | "routing_runs" | "outcome_matrix";

export interface RoutingArtifactPayload {
  set_id: string;
  artifact: RoutingArtifactName;
  content:
    | RoutingReport
    | { records: Record<string, unknown>[] }
    | Record<string, unknown>;
}

export interface RoutingRecommendationsPayload {
  set_id: string;
  recommendations: RoutingRecommendation[];
}

// routing-calibration (#266): the calibration gates and the shadow kNN
// recommender. Read-only, like everything above it — no surface here
// changes a routing decision, and no payload carries a filesystem path.
export type RoutingGateId =
  | "telemetry_complete"
  | "labeled_volume"
  | "heldout_evaluated"
  | "false_downgrade"
  | "floors_authoritative";

export type RoutingGateStatus = "pass" | "fail" | "insufficient_data";

// Addressable gate evidence (FR-E3-1): a closed set of coordinates the
// panel opens through the existing read-only surfaces — never an opaque
// string, never a path.
export type RoutingGateEvidenceRef =
  | { kind: "evidence_set"; evidence_set_id: string }
  | { kind: "task"; evidence_set_id: string; task_id: string }
  | { kind: "evaluation_report" }
  | { kind: "evaluation_result"; evidence_set_id: string; task_id: string };

export interface RoutingGate {
  id: RoutingGateId;
  status: RoutingGateStatus;
  measured: number | string | null;
  threshold: number | string | null;
  reason: string | null;
  evidence_refs: RoutingGateEvidenceRef[];
}

export interface RoutingCalibrationReport {
  schema_version: 1;
  corpus_id: string;
  policy_id: string;
  corpus: { sets: number; invalid_sets: number; labeled_tasks: number };
  gates: RoutingGate[];
  calibrated: boolean;
}

// The evaluation aggregates rendered BESIDE the verdicts. `agreement` is
// here on purpose: no gate consumes it, and a recommender that keeps
// everything clears every gate honestly while proposing nothing — the
// gates are the safety reading, agreement is the usefulness one.
export interface RoutingEvaluationSummary {
  present: boolean;
  stale: boolean;
  stale_reasons: string[];
  agreement: number | null;
  compared: number | null;
  evaluated: number | null;
  refused: number | null;
  unresolved_tier: number | null;
  unevaluable: number | null;
  false_downgrades: number | null;
  false_downgrade_rate: number | null;
  floor_violations: number | null;
}

export interface RoutingEvaluationPolicy {
  feature_vocabulary: string;
  k: number;
  k_min: number;
  distance_metric: string;
  vote_epsilon: number;
  normalization: string;
  tier_floor: string;
  policy_source_digest: string | null;
  max_false_downgrade_rate: number;
}

export type RoutingPayloadState = "report" | "insufficient_data";

export interface RoutingCalibrationPayload {
  state: RoutingPayloadState;
  reason: string | null;
  report: RoutingCalibrationReport | null;
  evaluation: RoutingEvaluationSummary;
  policy: RoutingEvaluationPolicy | null;
}

export interface RoutingEvaluationReport {
  schema_version: 1;
  corpus_id: string;
  policy_id: string;
  policy: RoutingEvaluationPolicy;
  split: "leave_one_task_out";
  results: {
    evidence_set_id: string;
    task_id: string;
    predicted: { outcome: RoutingOutcome; suggested: RoutingSuggestion };
    truth: { outcome: RoutingOutcome; suggested: RoutingSuggestion };
    downgrade_flag: boolean;
  }[];
  agreement: number | null;
  false_downgrades: number;
  evaluated: number;
  unevaluable: number;
  false_downgrade_rate: number | null;
  floor_violations: number;
  compared: number;
  refused: number;
  unresolved_tier: number;
}

export interface RoutingEvaluationPayload {
  state: RoutingPayloadState;
  reason: string | null;
  report: RoutingEvaluationReport | null;
  staleness: { stale: boolean; reasons: string[] } | null;
}

export type RoutingSuggestion = {
  arm: "always_best" | "always_cheapest";
  profile_id: string;
} | null;

export interface RoutingKnnRecommendation {
  schema_version: 1;
  evidence_set_id: string;
  task_id: string;
  policy_id: string;
  outcome: RoutingOutcome;
  suggested: RoutingSuggestion;
  neighbors: {
    evidence_set_id: string;
    task_id: string;
    distance: number;
    label: { outcome: RoutingOutcome; suggested: RoutingSuggestion };
    evidence_refs: {
      evidence_set_id: string;
      artifact: string;
      locator: RoutingEvidenceLocator;
    }[];
  }[];
  k: number;
  k_min: number;
  distance_metric: string;
  insufficient_reason: string | null;
}

export interface RoutingKnnPayload {
  state: RoutingPayloadState;
  reason: string | null;
  set_id: string;
  recommendations: RoutingKnnRecommendation[];
}

// #293: mirrors the server payloads exactly (the Studio never
// re-derives a figure).
export interface SimilarNeighbor {
  session_key: string;
  id: number | null;
  project_path: string | null;
  started_at: string | null;
  model: string | null;
  turn_count: number | null;
  error_count: number | null;
  tags: SessionTagsInfo | null;
  score: number;
  basis: string;
  kpi: Record<string, unknown> | null;
  /** What this neighbour has in common with the source session, so
   *  "similar" can be said in words a person can check. */
  shared: {
    /** Shared tools that few sessions use, rarest first. */
    tools: string[];
    /** How many shared tools were the everyday kind (used by most sessions). */
    common_tools: number;
    error_types: string[];
    files: string[];
    same_project: boolean;
  } | null;
}

export interface SimilarResponse {
  session_id: number;
  basis: string;
  scores_are: string;
  neighbors: SimilarNeighbor[];
}

// E1 (#65): per-developer rollup. `is_single_developer` is not a
// convenience flag — every real store is single-developer today, so the
// UI has to explain that rather than render an empty-looking team view.
export interface DeveloperRow {
  developer_id: string;
  display_name: string | null;
  sessions: number;
  turns: number;
  tool_calls: number;
  errors: number;
  projects: number;
  first_seen: string | null;
  last_seen: string | null;
  // null = no priced turns. Unknown cost, NOT zero cost — the panel
  // renders an em dash rather than $0.00.
  cost_usd: number | null;
  // Coverage is priced_turns out of priceable_turns — turns that were
  // pricing candidates (they carry token counts). NOT out of `turns`:
  // user turns have no model and are never priced, so that ratio would
  // show a fully-priced developer as permanently partial.
  priced_turns: number;
  priceable_turns: number;
}

export interface DeveloperAggregates {
  developers: DeveloperRow[];
  developer_count: number;
  is_single_developer: boolean;
  unattributed_sessions: number;
  registered_without_sessions: string[];
}

// The Analysis pipeline (#65 UX): each step reports whether it has been
// DONE (derived from the store, not a flag) and whether a run is in
// flight, so the page can be operated rather than merely read.
export interface PipelineStep {
  id: string;
  title: string;
  blurb: string;
  done: boolean;
  optional: boolean;
  job: {
    state: "idle" | "running" | "done" | "failed";
    message?: string;
    /** Done with nothing to do BY CONFIGURATION (no benchmark runs root). */
    skipped?: boolean;
    seconds?: number;
    /** The judge step reports after every turn (JudgeProgress); the
     *  embed step after every session (EmbedProgress). */
    progress?: JudgeProgress | EmbedProgress | CorrelateProgress;
  };
}

/** Running counts from the judge step: written as each turn is judged. */
export interface JudgeProgress {
  total: number;
  labeled: number;
  parse_ok: number;
  parse_failed: number;
  last_error: string;
  judge: string;
}

/** How the judge step runs; `judge` blank = the judge configured in
 *  Settings. */
export interface JudgeOptions {
  judge?: string;
  workers?: number;
  limit?: number;
  rubric_name?: string;
  only_labelled_by?: string;
}

/** Per-step options for run/<step> and run-all; `steps` on run-all
 *  runs that ordered subset (the Similar tab runs embed + similar). */
export interface PipelineRun {
  load?: LoadSelection;
  judge?: JudgeOptions;
  steps?: string[];
  /** Copilot session ids to scope the judge and KPI steps to. */
  sessions?: string[];
}

/** Running counts from the embed step. */
export interface EmbedProgress {
  total: number;
  done: number;
  embedded: number;
  failed: number;
  unembeddable: number;
  last_error: string;
}

/** The correlate scan's live counters (CorrelationStats.as_dict()). */
export interface CorrelateProgress {
  scanned: number;
  skipped_run_records: number;
  out_of_scope: number;
  with_session_id: number;
  null_session_id: number;
  linked: number;
  unmatched: number;
  duplicate_session_id: number;
  scores_ingested: number;
  scores_missing: number;
}

export interface EmbedModels {
  configured: { backend: string; model: string; spec: string; model_set: boolean };
  backend: string;
  /** Only models the server says can embed (Ollama /api/show capabilities). */
  models: string[];
  /** Served models that cannot embed (chat models), left off the list. */
  not_embedding?: string[];
  reachable: boolean;
  url: string;
  error?: string;
}

/** Which discovered sessions "Load sessions" reads; every field blank
 *  = everything. `since` is YYYY-MM-DD. */
export interface LoadSelection {
  copilots?: string[];
  since?: string;
  limit?: number;
  session_ids?: string[];
}

/** One discovered session, from its transcript files alone (nothing
 *  parsed): enough to decide whether to read it. */
export interface DiscoveredSession {
  copilot: string;
  session_id: string;
  source: string;
  files: number;
  bytes: number;
  modified: string;
  modified_epoch: number;
  loaded: boolean;
  /** The store's row id once loaded, for the link to its session page. */
  store_id?: number | null;
}

export interface DiscoveredSessions {
  sessions: DiscoveredSession[];
  total: number;
  total_bytes: number;
  new: number;
  new_bytes: number;
  cap: number;
}

export interface PipelineStatus {
  steps: PipelineStep[];
  /** State of the whole-pipeline run, tracked server-side so it
   *  survives a page reload. */
  all: { state: "idle" | "running" | "done" | "failed"; message?: string; seconds?: number };
  counts: {
    sessions: number;
    /** Sessions with an embedding vector, and SIMILAR_TO links in the graph. */
    embedded: number;
    similar_edges: number;
    labels: number;
    /** Rows the judge WROTE but could not parse — attempts, not labels. */
    label_failures: number;
    kpis: number;
    graph_nodes: number;
    /** Sessions the noise rule excluded from `sessions` (#307). */
    excluded_noise: number;
  };
  /** False when the store did not answer: the counts above are then
   *  zeros from a failed measurement, not an empty store. */
  store_reachable: boolean;
}

// Team (#174): the shared store's status — who is active (a heartbeat
// within the window), what they are on, cost per developer / project /
// time window. Read-only.
export interface TeamRollup {
  sessions: number;
  turns: number;
  /** null = no priced turn in the window (never 0). */
  cost_usd: number | null;
  priced_turns: number;
  priceable_turns: number;
}

export type TeamWindow = "today" | "7d" | "30d";

export interface TeamDeveloper {
  developer_id: string;
  display_name: string | null;
  liveness: "active" | "idle" | "unknown";
  current: {
    project_path: string | null;
    session_id: string | null;
    phase: string | null;
    feature_id: string | null;
    checkpoint_count: number;
    at: string;
  } | null;
  windows: Record<TeamWindow, TeamRollup>;
}

export interface TeamAlert {
  kind:
    | "budget"
    | "runaway-turns"
    | "runaway-errors"
    | "runaway-cost"
    | "auto-build-cost"
    | "auto-build-wall-clock";
  level: "warning" | "breach";
  scope: "team" | "developer" | "project" | "session" | "run";
  /** A developer id, a project path, "team", the session (runaway kinds),
   *  or the auto-build run (auto-build kinds). */
  subject:
    | string
    | { session_id: number; session_key: string; developer_id: string; project_path: string | null }
    | { key: string; feature_id: string | null; ledger: string | null; pr_number: number | null };
  window?: "today" | "30d" | null;
  /** One sentence, in words, with the figures and the threshold. */
  message: string;
  figures: Record<string, number>;
}

export interface TeamAlerts {
  alerts: TeamAlert[];
  breaches: number;
  warnings: number;
  budgets: Record<string, number | null>;
  runaway: Record<string, number>;
  /** Always true: alerts are re-derived from the store on every read. */
  derived: boolean;
}

// ── Auto-build runs (#190 §12, auto-build-run-surface) ────────────────
// One record per ledger the driver wrote, derived on each request. The
// outcome is the driver's word — "landed", "terminated_policy", or null
// when it has not concluded — never pass/fail.

export type RunVerdict = "merged_unmodified" | "merged_with_fixes" | "rejected";

export interface RunEvent {
  ts: string | null;
  event: string;
  detail: string | null;
}

export interface RunPhase {
  n: number | null;
  title: string | null;
  status: string | null;
  rounds: number | null;
  review_verdict: string | null;
  fix_sessions: number;
  commits: number;
  /** #415: the build session the driver ran for this phase. null when the
   *  phase wrote no result file; session_id null when the result named no
   *  session; store_id null when that session is not loaded in the store. */
  session: {
    copilot: string | null;
    session_id: string | null;
    store_id: number | null;
  } | null;
  /** #649: whether the phase reported done, and what the ledger's checks
   *  say about that hand-off. */
  claim: { state: ClaimState; checks: Record<ClaimCheck, ClaimWord> };
}

/** A record that is missing, unreadable or older than the check is unknown. */
export type ClaimWord = "contradicted" | "held" | "unknown";
export type ClaimCheck = "tests" | "tasks" | "review_first_round";
/** contradicted, held and undetermined are the phases that reported done. */
export type ClaimState =
  | "no_hand_off"
  | "declared_incomplete"
  | "contradicted"
  | "held"
  | "undetermined";

/** The counts of one run's phases, or of every listed run's together. */
export type CompletionClaims = Record<ClaimState, number> & {
  phases: number;
  reported_done: number;
  /** contradicted / (contradicted + held); null when no phase was checked. */
  rate: number | null;
  /** Over the phases that reported done. */
  checks: Record<ClaimCheck, Record<ClaimWord, number>>;
};

export interface AutoBuildRun {
  /** The backend a routed run recorded; null for an unrouted run. */
  backend: string | null;
  key: string;
  feature_id: string | null;
  profile: string | null;
  branch: string | null;
  base_ref: string | null;
  status: string | null;
  outcome: string | null;
  disposition: { reason: string | null; detail: string | null; phase: number | null };
  /** The reviewer readiness probe preflight ran; null when the ledger
   *  has no readable reviewer-probe.json. */
  probe: {
    provider: string | null;
    requested_provider: string | null;
    verdict: string | null;
    parseable: boolean;
    duration_sec: number | null;
    invocation_cost_usd: number | null;
    error: string | null;
  } | null;
  /** Terminations the run already survived, oldest first: the driver
   *  keeps each under a dated name when the run is resumed or
   *  terminates again, so a landing after one is not a plain landing. */
  earlier_terminations: {
    reason: string | null;
    detail: string | null;
    phase: number | null;
    created: string | null;
    file: string;
  }[];
  /** Per phase, the reviewer fallback its newest review round took:
   *  `from` produced no review, `to` gated the round. */
  fallbacks: {
    phase: number | null;
    round: number | null;
    from: string | null;
    error: string | null;
    to: string | null;
  }[];
  /** The driver writes nothing more: done, terminated, parked, aborted. */
  concluded: boolean;
  /** The state was written within the active window. Freshness only:
   *  a build phase longer than the window is stale and still running. */
  live: boolean;
  started_at: string | null;
  updated_at: string | null;
  elapsed_sec: number | null;
  caps: {
    phases: number | null;
    fix_sessions_per_phase: number | null;
    wall_clock_sec: number | null;
    cost_usd: number | null;
  };
  cost: { metered_usd: number; estimated_usd: number };
  phases: { planned: number | null; done: number; current: number | null; items: RunPhase[] };
  completion_claims: CompletionClaims;
  verifiers: {
    admission_mapped: number | null;
    results: { green: number; total: number; frs: { fr: string; green: boolean }[] } | null;
  };
  policy_decisions: RunEvent[];
  escalations: number;
  /** No ledger writes a score today; null means "no score channel". */
  scores: null;
  pr: { number: number | null; url: string | null };
  ledger: string;
  verdict: { verdict: RunVerdict; note: string | null; set_at: string | null } | null;
}

export interface AutoBuildRunDetail extends AutoBuildRun {
  events: RunEvent[];
  triage_report: string | null;
}

export interface AutoBuildRuns {
  root: { path: string; is_dir: boolean; subdirs: string[] };
  active_window_seconds: number;
  runs: AutoBuildRun[];
  summary: {
    total: number;
    live: number;
    by_outcome: Record<string, number>;
    no_outcome: number;
    by_verdict: Record<RunVerdict, number>;
    unlabelled: number;
    completion_claims: CompletionClaims;
  };
  skipped: { ledger: string; reason: string }[];
  duplicates: number;
  verdicts_without_ledger: number;
  verdicts: RunVerdict[];
}

// ── The review record of one run (#532, GET /api/runs/{key}/review) ──
// Derived from the run's ledger, its spec directory and git on each
// request; the page reads it and changes nothing.

/** The seven states of a gate (FR-3). */
export type GateState =
  | "passed"
  | "failed"
  | "parked"
  | "bypassed"
  | "inconclusive"
  | "missing"
  | "stale";

export type GateKind =
  "tests" | "tasks" | "review" | "verifier" | "landing-tests";

/** The evidence ids an item stands on, and the project-relative paths
 *  of the files it names that are missing. */
export interface EvidenceLinks {
  evidence: string[];
  missing: string[];
}

/** The human decision a bypassed gate stands on (FR-4). */
export interface GateDecision extends EvidenceLinks {
  escalation: string | null;
  reason: string | null;
  resolved_by: string | null;
  resolved_at: string | null;
  resolution: string | null;
}

export interface ReviewGate extends EvidenceLinks {
  /** phase-<n>/<kind>, run/verifier/<FR> or run/landing-tests (FR-2). */
  id: string;
  phase: number | null;
  kind: GateKind;
  state: GateState;
  /** The ledger's own word: test_rc=0, noted, PASS, bypass, rc=1 … */
  recorded: string | null;
  at: string | null;
  detail: string | null;
  /** The open escalation that parks this gate. */
  escalation: string | null;
  decision: GateDecision | null;
  /** For a stale gate (FR-5 rule 2): the state it had before. */
  prior_state: GateState | null;
}

export interface ReviewCheckpoint extends EvidenceLinks {
  /** start or resume-<k> (FR-2, FR-6). */
  id: string;
  at: string | null;
  text: string | null;
}

export interface ReviewFinding {
  id: string | null;
  severity: string | null;
  file: string | null;
  line_hint: string | null;
  description: string | null;
  disposition: string | null;
}

/** The newest findings round of a phase, as the reviewer wrote it (FR-8). */
export interface ReviewFindings extends EvidenceLinks {
  round: number;
  readable: boolean;
  reviewer_provider: string | null;
  verdict: string | null;
  items: ReviewFinding[];
  counts: Record<string, number>;
}

export interface ChangedFile {
  status: string;
  path: string;
  /** Under specs/<feature-id>/: a spec, plan or task edit. */
  spec: boolean;
}

export interface ReviewPhase {
  n: number | null;
  title: string | null;
  status: string | null;
  since_checkpoint: boolean;
  finished_at: string | null;
  finish_recorded: boolean;
  base: string | null;
  head: string | null;
  changed_files: ChangedFile[] | null;
  changed_files_reason: string | null;
  findings: ReviewFindings | null;
}

export interface ReviewEscalation extends EvidenceLinks {
  id: string | null;
  reason: string | null;
  detail: string | null;
  phase: number | null;
  created: string | null;
  /** The driver's recorded actions, word for word. */
  human_actions: string[];
  resumable: boolean | null;
  /** For an open review_breaker: the guarded command and its choices. */
  review_decide: { command: string; choices: string[] } | null;
}

export interface ReviewDecision extends EvidenceLinks {
  kind: "parked" | "milestone" | "terminated";
  reason: string | null;
  detail: string | null;
  phase: number | null;
  at: string | null;
  escalations: ReviewEscalation[];
  signoff: ({ line: string; file: string } & EvidenceLinks) | null;
  /** For a termination: what its record says about --resume. */
  resumable: boolean | null;
  resume_command: string | null;
}

export interface EvidenceEntry {
  /** One URL segment: <area>--<path with / written as -->. */
  id: string;
  label: string;
  /** Relative to the project directory. */
  path: string;
  exists: boolean;
}

export interface RunReview {
  key: string;
  feature_id: string | null;
  /** /runs/<key> */
  page: string;
  spec_dir: string | null;
  spec_reason: string | null;
  run: AutoBuildRun;
  staleness: {
    status: {
      stale: boolean;
      last_write_at: string | null;
      seconds_since_write: number | null;
      window_seconds: number;
    };
    branch: {
      checked: boolean;
      reason: string | null;
      stale: boolean;
      reference: string | null;
      reference_phase: number | null;
      branch: string | null;
      commits_after: { sha: string; subject: string }[];
    };
  };
  checkpoints: ReviewCheckpoint[];
  last_checkpoint: string;
  phases: ReviewPhase[];
  gates: ReviewGate[];
  decision: ReviewDecision | null;
  evidence: EvidenceEntry[];
  /** What the page says above its first section: an archived run, a
   * state.json version the view does not know, phase keys it did not read.
   * Empty when nothing. */
  notices: string[];
}

/** GET /api/runs/{key}/evidence/{evidence_id}: one listed file's text. */
export interface RunEvidence {
  id: string;
  label: string;
  path: string;
  text: string;
  bytes: number;
  truncated: boolean;
}

export interface TeamStatus {
  store: { dialect: string; shared: boolean };
  alerts?: TeamAlerts;
  now: string;
  active_window_seconds: number;
  developers: TeamDeveloper[];
  projects: {
    project_path: string;
    developers: string[];
    windows: Record<TeamWindow, TeamRollup>;
  }[];
  totals: {
    developers: number;
    active_now: number;
    windows: Record<TeamWindow, TeamRollup>;
    unstamped_turns: number;
  };
}

// Ask: a question in words, answered by the judge in Settings through
// read-only lookups. POST /api/ask streams one NDJSON event per line.
export interface AskInfo {
  judge: { spec: string; backend: string; model: string; source: string };
  examples: string[];
  tools: { name: string; purpose: string }[];
  max_steps: number;
  facts: {
    sessions: number;
    first_session: string | null;
    last_session: string | null;
    copilots: { copilot: string; sessions: number }[];
    /** Exact, over the sessions the pages count. */
    project_count: number;
    /** The busiest projects, at most top_projects_cap of them. */
    top_projects: { project_path: string; sessions: number }[];
    top_projects_cap: number;
    sessions_with_archived_text: number;
    sessions_with_analyses: number;
    /** From a read-only open, not a path check. */
    graph_state: "ready" | "absent" | "unbuilt" | "unopenable" | "kuzu-missing";
  };
}

export type AskEvent =
  | { event: "judge"; judge: string; source: string }
  | { event: "step"; n: number; tool: string; args: Record<string, unknown>; why: string; seconds: number }
  | {
      event: "result";
      n: number;
      summary: string;
      chars: number;
      truncated: boolean;
      error: string | null;
      session_ids: number[];
      /** Exactly what the judge was given for this step (capped). */
      result_text: string;
      seconds: number;
    }
  | {
      event: "answer";
      markdown: string;
      /** Cited by the model AND returned by a lookup. */
      sessions: number[];
      /** Cited by the model, never seen in any lookup. */
      unverified: number[];
      /** Every session id any lookup returned. */
      evidence: number[];
      seconds: number;
      steps: number;
    }
  | { event: "error"; error: string; prerequisite?: string };

export interface AskTurn {
  question: string;
  answer: string;
}

/** Read an NDJSON stream line by line, calling ``onEvent`` per parsed
 *  line. Resolves when the stream ends; rejects on a non-2xx status or
 *  when ``signal`` aborts. */
async function streamNdjson(
  path: string,
  body: unknown,
  onEvent: (ev: AskEvent) => void,
  signal?: AbortSignal,
): Promise<void> {
  const r = await fetch(`${BASE}${path}`, {
    method: "POST",
    headers: { "Content-Type": "application/json" },
    body: JSON.stringify(body),
    signal,
  });
  if (!r.ok || !r.body) throw new Error(`POST ${path} → ${r.status}`);
  const reader = r.body.getReader();
  const decoder = new TextDecoder();
  let buffer = "";
  for (;;) {
    const { value, done } = await reader.read();
    buffer += decoder.decode(value ?? new Uint8Array(), { stream: !done });
    let nl = buffer.indexOf("\n");
    while (nl >= 0) {
      const line = buffer.slice(0, nl).trim();
      buffer = buffer.slice(nl + 1);
      if (line) onEvent(JSON.parse(line) as AskEvent);
      nl = buffer.indexOf("\n");
    }
    if (done) break;
  }
  if (buffer.trim()) onEvent(JSON.parse(buffer.trim()) as AskEvent);
}

// ── #313 judge validation ─────────────────────────────────────────────
export interface JudgeRuns {
  rubrics: { source: string; name: string; turns: number; first: string | null; last: string | null; judge: string }[];
  humans: { source: string; labeler: string; turns: number; first: string | null; last: string | null }[];
  min_pairs: number;
}
export interface LabelAgreement {
  label: string;
  n: number;
  agreement: number | null;
  kappa: number | null;
  a_true: number;
  b_true: number;
  sufficient: boolean;
}
/** How often a reply contradicts the agent saying the work is finished
 *  (#649). `line` is the one text to print: `rate` is null, with every
 *  reason, unless enough labels of a person stand beside the judge's. */
export interface CompletionClaimEstimate {
  claims: number | null;
  decided: number | null;
  contradicted: number | null;
  min_pairs: number;
  rate: number | null;
  reasons: string[];
  line: string;
}
export interface AgreementReport {
  a: string;
  b: string;
  turns_a: number;
  turns_b: number;
  turns_shared: number;
  min_pairs: number;
  labels: LabelAgreement[];
  completion_claims: CompletionClaimEstimate;
  sentiment: { n: number; exact: number | null; sufficient: boolean };
  interaction_quality: { n: number; within_1: number | null; exact: number | null; sufficient: boolean };
  basis: string;
}
/** What the configured judge backend serves (Ollama: /api/tags; an
 *  OpenAI-compatible server such as vLLM: /v1/models), from the SAVED
 *  configuration. `models` is empty for backends with no catalogue. */
export interface JudgeModels {
  backend: string;
  reachable: boolean;
  url: string;
  models: string[];
  error?: string;
  /** The exact URL the catalogue was read from, when it failed. */
  list_url?: string;
  /** The judge a run with no explicit choice uses, and where it is set. */
  configured: {
    spec: string;
    backend: string;
    model: string;
    source: "settings" | "packaged default";
    by_copilot: Record<string, string>;
  };
}

export const api = {
  pipelineStatus: () => get<PipelineStatus>("/api/pipeline/status"),
  judgeModels: () => get<JudgeModels>("/api/judge/models"),
  teamAlerts: () => get<TeamAlerts>("/api/team/alerts"),
  teamStatus: (window?: number) =>
    get<TeamStatus>(`/api/team/status${window ? `?window=${window}` : ""}`),
  autoBuildRuns: () => get<AutoBuildRuns>("/api/runs"),
  autoBuildRun: (key: string) =>
    get<AutoBuildRunDetail>(`/api/runs/${encodeURIComponent(key)}`),
  /** #532: the review record of one run. The status is kept so the page
   *  can tell an unknown run (404) from a failure. GET only. */
  runReview: (key: string) =>
    getOrFailure<RunReview>(`/api/runs/${encodeURIComponent(key)}/review`),
  /** #532: the text of one file of the run's closed evidence list, by id. GET only. */
  runEvidence: (key: string, evidenceId: string) =>
    getOrFailure<RunEvidence>(
      `/api/runs/${encodeURIComponent(key)}/evidence/${encodeURIComponent(evidenceId)}`,
    ),
  /** Record the human verdict on a run's PR; returns the run. */
  setRunVerdict: async (key: string, verdict: RunVerdict, note: string | null) => {
    const r = await fetch(`${BASE}/api/runs/${encodeURIComponent(key)}/verdict`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ verdict, note }),
    });
    if (!r.ok) {
      const body = await r.json().catch(() => ({}));
      throw new Error(body?.detail || `verdict → ${r.status}`);
    }
    return (await r.json()) as AutoBuildRun;
  },
  /** Remove the verdict; returns the run. */
  clearRunVerdict: async (key: string) => {
    const r = await fetch(`${BASE}/api/runs/${encodeURIComponent(key)}/verdict`, {
      method: "DELETE",
    });
    if (!r.ok) {
      const body = await r.json().catch(() => ({}));
      throw new Error(body?.detail || `verdict → ${r.status}`);
    }
    return (await r.json()) as AutoBuildRun;
  },
  askInfo: () => get<AskInfo>("/api/ask"),
  ask: (
    question: string,
    history: AskTurn[],
    onEvent: (ev: AskEvent) => void,
    signal?: AbortSignal,
  ) => streamNdjson("/api/ask", { question, history }, onEvent, signal),
  pipelineSessions: (params: { copilot?: string; since?: string; limit?: number }) => {
    const q = new URLSearchParams();
    if (params.copilot) q.set("copilot", params.copilot);
    if (params.since) q.set("since", params.since);
    if (params.limit) q.set("limit", String(params.limit));
    const qs = q.toString();
    return get<DiscoveredSessions>(`/api/pipeline/sessions${qs ? `?${qs}` : ""}`);
  },
  runAll: async (includeJudge: boolean, opts?: PipelineRun) => {
    const r = await fetch(
      `${BASE}/api/pipeline/run-all?include_judge=${includeJudge}`,
      {
        method: "POST",
        headers: { "Content-Type": "application/json" },
        body: JSON.stringify(opts ?? null),
      },
    );
    if (!r.ok) {
      const body = await r.json().catch(() => ({}));
      throw new Error(body?.detail || `run-all → ${r.status}`);
    }
    return r.json();
  },
  runStep: async (step: string, opts?: PipelineRun) => {
    const r = await fetch(`${BASE}/api/pipeline/run/${step}`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(opts ?? null),
    });
    if (!r.ok) {
      // 409 means "already running" — a normal thing to hit by
      // double-clicking, so it is surfaced as text, not thrown as a fault.
      const body = await r.json().catch(() => ({}));
      throw new Error(body?.detail || `run ${step} → ${r.status}`);
    }
    return r.json();
  },
  dashboard: () => get<DashboardKpis>("/api/dashboard/kpis"),
  developers: () => get<DeveloperAggregates>("/api/dashboard/developers"),
  labels: () => get<LabelDistribution>("/api/dashboard/labels"),
  costByOutcome: () => get<CostByOutcome>("/api/dashboard/cost"),
  latency: () => get<DashboardLatency>("/api/dashboard/latency"),
  recentErrors: () => get<{ errors: RecentError[] }>("/api/resources/recent-errors"),
  phaseProcess: () => get<PhaseProcessReport>("/api/dashboard/phase-process"),
  predictEffort: (projectPath = "") =>
    get<EffortEstimate>(`/api/predict/effort?project_path=${encodeURIComponent(projectPath)}`),
  predictOutcome: () => get<OutcomePrediction>("/api/predict/outcome"),
  labelCorrelation: () => get<LabelCorrelation>("/api/labels/correlation"),
  labelTraces: (label: string, limit = 50) =>
    get<{ label: string; traces: LabelTrace[] }>(
      `/api/labels/${encodeURIComponent(label)}/traces?limit=${limit}`,
    ),
  health: () => get<{ status: string }>("/api/health"),
  docs: () => get<DocsIndex>("/api/docs"),
  doc: (slug: string) => get<DocPayload>(`/api/docs/${encodeURIComponent(slug)}`),
  // The Graph page: a session or a project and what it is connected to,
  // the drill-ins behind a tool and a file, and the query catalogue.
  graphProjects: () => get<{ projects: { path: string; sessions: number }[] }>("/api/graph/projects"),
  graphSession: (id: number) => getOrFailure<SessionNeighbourhood>(`/api/graph/session/${id}`),
  graphSessionTool: (id: number, tool: string) =>
    get<ToolTurns>(`/api/graph/session/${id}/tool/${encodeURIComponent(tool)}`),
  graphFile: (path: string) => get<FileSessions>(`/api/graph/file?path=${encodeURIComponent(path)}`),
  graphProject: (path: string) =>
    getOrFailure<ProjectNeighbourhood>(`/api/graph/project?path=${encodeURIComponent(path)}`),
  graphCatalogue: () => get<{ queries: CatalogueEntry[] }>("/api/graph/catalogue"),
  graphCatalogueRun: (id: string, params: Record<string, string>) =>
    post<CatalogueResult>(`/api/graph/catalogue/${encodeURIComponent(id)}`, { params }),
  graphExpand: (label: string, keyField: string, keyValue: string) =>
    get<GraphExpand>(
      `/api/graph/expand?label=${encodeURIComponent(label)}&key_field=${encodeURIComponent(keyField)}&key_value=${encodeURIComponent(keyValue)}`,
    ),
  benchmark: () => get<BenchmarkSummary>("/api/dashboard/benchmark"),
  sessions: (
    filters: SessionFilters,
    includeNoise = false,
    sort: SessionSort = "started_at",
    order: "asc" | "desc" = "desc",
    offset = 0,
  ) => {
    const p = new URLSearchParams({
      include_noise: String(includeNoise),
      sort,
      order,
      offset: String(offset),
    });
    for (const [k, v] of Object.entries(filters)) {
      if (v !== undefined && v !== null && v !== "") p.set(k, String(v));
    }
    return get<SessionsResponse>(`/api/sessions?${p.toString()}`);
  },
  /** Ranked full-text search over archived turns (#371 A2), with the
   *  archive's coverage. */
  search: (q: string, limit = 50) =>
    get<SearchResponse>(`/api/search?q=${encodeURIComponent(q)}&limit=${limit}`),
  /** #371 A4b: sessions grouped by one dimension of the harness stamp. */
  harness: (by?: string) =>
    get<HarnessAggregates>(`/api/dashboard/harness${by ? `?by=${encodeURIComponent(by)}` : ""}`),
  session: (id: number) => get<SessionDetail>(`/api/sessions/${id}`),
  /** Set or clear a hand-set tag; returns the session's tags after. */
  setSessionTag: async (id: number, tag: "favorite" | "todo", on: boolean) => {
    const r = await fetch(`${BASE}/api/sessions/${id}/tags/${tag}`, {
      method: "PUT",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ on }),
    });
    if (!r.ok) {
      const body = await r.json().catch(() => ({}));
      throw new Error(body?.detail || `tag ${tag} → ${r.status}`);
    }
    return (await r.json()) as { id: number; tags: SessionTagsInfo };
  },
  /** Write one feedback row (#371 A3); the server sets the source. A
   *  refused row (400/404) throws with the server's reason. */
  addFeedback: async (id: number, body: FeedbackWrite) => {
    const r = await fetch(`${BASE}/api/sessions/${id}/feedback`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify(body),
    });
    if (!r.ok) {
      const parsed = await r.json().catch(() => ({}));
      throw new Error(typeof parsed?.detail === "string" ? parsed.detail : `feedback → ${r.status}`);
    }
    return (await r.json()) as FeedbackRow;
  },
  /** The offered feedback names and the type each takes: the server's one list. */
  feedbackVocabulary: () =>
    get<{ names: { name: string; type: "bool" | "num" | "text"; min?: number; max?: number }[] }>(
      "/api/feedback/vocabulary",
    ),
  /** Every feedback row on the session, current and superseded, newest first. */
  sessionFeedback: (id: number) =>
    get<{ id: number; feedback: FeedbackRow[] }>(`/api/sessions/${id}/feedback`),
  sessionAnalysis: (id: number) =>
    get<SessionAnalysisResponse>(`/api/sessions/${id}/analysis`),
  // #371 A6: which session this one was resumed from, proven by turn
  // identifiers the transcript preserves — never inferred from timing.
  sessionThread: (id: number) =>
    get<LineageView>(`/api/sessions/${id}/thread`),
  runSessionAnalysis: (
    id: number,
    kind: AnalysisKind,
    opts: { judge?: string; force?: boolean } = {},
  ) =>
    postOrFailure<AnalysisRow & { judge: string }>(
      `/api/sessions/${id}/analysis/${kind}`,
      opts,
    ),
  // Body-preserving: an unbuilt or unopenable store answers 503 with
  // guidance the page must show, not "not available yet".
  graphCounts: () => getOrFailure<GraphCounts>("/api/graph/node-counts"),
  // #293: read-only similarity. The body-preserving variant because
  // the prerequisite states are the point (FR-C); a thrown status
  // alone cannot distinguish them.
  similar: (id: number, limit = 10) =>
    getOrFailure<SimilarResponse>(
      `/api/sessions/${id}/similar?limit=${limit}`,
    ),
  graphQuery: (cypher: string) =>
    post<{ rows: Record<string, unknown>[] }>("/api/graph/query", { cypher }),
  settings: () => get<Record<string, unknown>>("/api/settings"),
  projectRedaction: () => get<{ projects: ProjectRedactionRow[] }>("/api/settings/projects"),
  config: () => get<ConfigResponse>("/api/config"),
  saveConfig: (values: Record<string, string>) =>
    put<{ ok: boolean }>("/api/config", { values }),
  // #100: on failure the server returns a curated `error` message plus a
  // stable `error_code` from a closed set (driver_missing / bad_dsn /
  // auth_failed / unreachable / database_missing / permission_denied /
  // unknown) — never driver exception text. Branch on error_code, render
  // error. #101 added three codes rejected BEFORE any connection is
  // attempted: scheme_not_allowed / host_not_allowed / sqlite_file_missing.
  testConnection: (dsn?: string) =>
    post<{
      ok: boolean;
      error?: string;
      error_code?: string;
      // The probe is READ-ONLY: it never creates the CCT schema, so a
      // connectable target that is not an analytics store reports
      // schema_present=false and sessions=null. Null is not zero — zero
      // would read as an empty CCT store.
      schema_present?: boolean;
      sessions?: number | null;
      dialect?: string;
    }>("/api/settings/test-connection", { dsn }),
  /** One small completion with the SAVED judge: "answered in 1.2 s"
   *  or the backend's own refusal, before a batch is run. */
  embedModels: () => get<EmbedModels>("/api/embed/models"),
  /** Embed one short string with the SAVED embedding settings. */
  testEmbedding: () =>
    post<{ ok: boolean; embedding: string; model?: string; dimensions?: number; seconds?: number; error?: string }>(
      "/api/embed/test",
      {},
    ),
  testJudge: () =>
    post<{ ok: boolean; judge: string; seconds?: number; answer?: string; error?: string }>(
      "/api/judge/test",
      {},
    ),
  analyze: (body: {
    judge?: string;
    limit?: number;
    session_id?: number;
    rubric_name?: string;
    only_labelled_by?: string;
  }) =>
    post<{ judge?: string; rubric_name: string; labeled?: number; by_copilot?: Record<string, unknown> }>(
      "/api/analyze",
      body,
    ),
  judgeRuns: () => get<JudgeRuns>("/api/judge/runs"),
  judgeAgreement: (a: string, b: string) =>
    get<AgreementReport>(
      `/api/judge/agreement?a=${encodeURIComponent(a)}&b=${encodeURIComponent(b)}`,
    ),
  // routing-shadow (#261): read-only shadow-mode surfaces.
  routingRegistry: () =>
    get<RoutingRegistryPayload>("/api/routing/registry"),
  // #400 S9: the LLM catalog; the edit keeps the editor's answer.
  llmCatalog: () => get<LlmCatalogView>("/api/llm/catalog"),
  llmExplain: (harness: string, target: string) =>
    getOrFailure<LlmExplain>(
      `/api/llm/explain?harness=${encodeURIComponent(harness)}&target=${encodeURIComponent(target)}`,
    ),
  llmEdit: llmEditRequest,
  routingEvidence: () =>
    get<{ sets: RoutingEvidenceEntry[] }>("/api/routing/evidence"),
  routingEvidenceSet: (setId: string) =>
    get<RoutingEvidenceDetail>(
      `/api/routing/evidence/${encodeURIComponent(setId)}`,
    ),
  routingRecommendations: (setId: string) =>
    get<RoutingRecommendationsPayload>(
      `/api/routing/evidence/${encodeURIComponent(setId)}/recommendations`,
    ),
  routingArtifact: (setId: string, artifact: RoutingArtifactName) =>
    get<RoutingArtifactPayload>(
      `/api/routing/evidence/${encodeURIComponent(setId)}/artifact/${artifact}`,
    ),
  // routing-calibration (#266): gates, the held-out evaluation, and the
  // shadow kNN recommendations served BESIDE the E2 ones.
  routingCalibration: () =>
    get<RoutingCalibrationPayload>("/api/routing/calibration"),
  routingEvaluation: () =>
    get<RoutingEvaluationPayload>("/api/routing/calibration/evaluation"),
  routingKnn: (setId: string) =>
    get<RoutingKnnPayload>(
      `/api/routing/evidence/${encodeURIComponent(setId)}/knn`,
    ),
};
