// The review page of one auto-build run (#532), as data — pure, so the
// states script can assert it: each gate's state as a word and a style
// (never colour alone), the header and the two staleness lines, the
// decision panel's rows, the gates grouped by phase, and the changed
// files split into spec files and the rest. Everything here restates
// what the record says; nothing decides or infers a state.

import type {
  ApiOutcome,
  ChangedFile,
  EvidenceEntry,
  GateKind,
  GateState,
  ReviewDecision,
  ReviewEscalation,
  ReviewGate,
  ReviewPhase,
  RunReview,
} from "@/lib/api";
import { duration } from "@/lib/runsView";

export type ReviewPageState = "review" | "not-found" | "error";

/** The page state from the API's answer alone: 404 is an unknown run,
 *  any other failure is a failure, never "not found". */
export function reviewPageState(o: ApiOutcome<RunReview>): ReviewPageState {
  if (o.ok) return "review";
  return o.status === 404 ? "not-found" : "error";
}

export function notFoundLine(key: string): string {
  return (
    `No auto-build run ${key} under the ledger root. It may have been archived or removed, ` +
    "or the API reads another ledger root (Settings → Auto-build runs)."
  );
}

/** Said once on the page (FR-12). */
export const ENFORCEMENT_NOTE =
  "This page shows what the driver recorded and enforces nothing: the gates, caps and decisions are the driver's " +
  "(scripts/auto-build-loop.sh). It only reads, and no decision can be made here — the commands below are text to copy.";

/** FR-12: under the advisory profile a gap or finding did not stop the run. */
export function advisoryNote(r: RunReview): string {
  if (r.run.profile !== "advisory") return "";
  return "This run is under the advisory profile: a task gap or a review finding was noted and did not stop the run.";
}

/** The label of a gate state is the state's own word. */
export const GATE_STATE_LABEL: Record<GateState, string> = {
  passed: "passed",
  failed: "failed",
  parked: "parked",
  bypassed: "bypassed",
  inconclusive: "inconclusive",
  missing: "missing",
  stale: "stale",
};

export const GATE_STATE_STYLE: Record<GateState, string> = {
  passed: "bg-emerald-100 text-emerald-800",
  failed: "bg-rose-100 text-rose-800",
  parked: "bg-amber-100 text-amber-900",
  bypassed: "bg-violet-100 text-violet-800",
  inconclusive: "bg-slate-100 text-slate-700",
  missing: "bg-white text-slate-700 border border-slate-400",
  stale: "bg-orange-100 text-orange-900",
};

/** "stale · was bypassed" — a stale gate keeps the state it stood in. */
export function gateLabel(g: ReviewGate): string {
  const word = GATE_STATE_LABEL[g.state] ?? g.state;
  return g.state === "stale" && g.prior_state
    ? `${word} · was ${g.prior_state}`
    : word;
}

export function gateStyle(g: ReviewGate): string {
  return GATE_STATE_STYLE[g.state] ?? GATE_STATE_STYLE.inconclusive;
}

export const GATE_KIND_LABEL: Record<GateKind, string> = {
  tests: "Tests",
  tasks: "Task check",
  review: "Review",
  verifier: "Verifier",
  "landing-tests": "Landing tests",
};

export function gateKindLabel(g: ReviewGate): string {
  const kind = GATE_KIND_LABEL[g.kind] ?? g.kind;
  if (g.kind === "verifier") return `${kind} ${g.id.split("/").pop()}`;
  return kind;
}

/** "2026-12-20 11:52:05 UTC" from the ledger's ISO time, unchanged otherwise. */
export function formatAt(ts: string | null): string {
  if (!ts) return "time not recorded";
  const m =
    /^(\d{4}-\d{2}-\d{2})T(\d{2}:\d{2}:\d{2})(?:\.\d+)?(Z|[+-]\d{2}:?\d{2})?$/.exec(
      ts,
    );
  if (!m) return ts;
  const zone =
    !m[3] || m[3] === "Z" || /^[+-]00:?00$/.test(m[3]) ? "UTC" : m[3];
  return `${m[1]} ${m[2]} ${zone}`;
}

/** "recorded test_rc=0 at 2026-12-20 09:12:00 UTC" — the ledger's own word. */
export function recordedLine(g: ReviewGate): string {
  if (g.recorded === null) return "nothing recorded";
  return g.at
    ? `recorded ${g.recorded} at ${formatAt(g.at)}`
    : `recorded ${g.recorded}`;
}

/** An HTML id for a link to one item (FR-2). Gate ids hold "/", which a
 *  fragment can carry but a CSS selector cannot, so it becomes "-". */
export function gateAnchor(id: string): string {
  return `gate-${id.replace(/\//g, "-")}`;
}

export function phaseAnchor(n: number | null): string {
  return n === null ? "phase-unnumbered" : `phase-${n}`;
}

export function checkpointAnchor(id: string): string {
  return `checkpoint-${id}`;
}

export const DECISION_ANCHOR = "decision";

export function shortSha(sha: string | null): string {
  return sha ? sha.slice(0, 12) : "—";
}

/** The header of the page: where the run is. */
export function headerRows(r: RunReview): { label: string; value: string }[] {
  const run = r.run;
  const current = run.phases.items.find((p) => p.n === run.phases.current);
  const planned =
    run.phases.planned === null ? "?" : String(run.phases.planned);
  const phase =
    run.phases.current === null
      ? "no phase recorded"
      : `${run.phases.current} of ${planned}${current?.title ? ` — ${current.title}` : ""}${current?.status ? ` (${current.status})` : ""}`;
  return [
    { label: "Feature", value: r.feature_id ?? "unknown feature" },
    { label: "Run", value: r.key },
    {
      label: "Branch",
      value: `${run.branch ?? "no branch recorded"}${run.base_ref ? ` from ${run.base_ref}` : ""}`,
    },
    {
      label: "Status",
      value: run.outcome
        ? `${run.status ?? "unknown"} · outcome ${run.outcome}`
        : `${run.status ?? "unknown"} · no outcome yet`,
    },
    { label: "Profile", value: run.profile ?? "not recorded" },
    { label: "Current phase", value: phase },
    {
      label: "Last state write",
      value: formatAt(r.staleness.status.last_write_at),
    },
  ];
}

/** FR-5 rule 1: is the driver still writing? A quiet run is not called running. */
export function statusStalenessLine(r: RunReview): string {
  const s = r.staleness.status;
  const window = duration(s.window_seconds);
  if (r.run.concluded) {
    return `The run has concluded (status ${r.run.status ?? "unknown"}): the driver writes no more state.`;
  }
  const ago =
    s.seconds_since_write === null ? null : duration(s.seconds_since_write);
  if (s.stale) {
    return ago === null
      ? `The driver has recorded no state write; the status is stale and this page does not call the run running.`
      : `The driver last wrote its state ${ago} ago, longer than the ${window} active window: the status is stale and this page does not call the run running.`;
  }
  return `In progress — the driver last wrote its state ${ago ?? "an unknown time"} ago, within the ${window} active window.`;
}

/** FR-5 rule 2: did the branch move after the last recorded review? */
export function branchStalenessLine(r: RunReview): string {
  const b = r.staleness.branch;
  if (!b.checked) {
    return `Evidence against the branch: not checked — ${b.reason ?? "no reason recorded"}. The evidence is not described as fresh.`;
  }
  const ref = `${shortSha(b.reference)} (the last reviewed commit, phase ${b.reference_phase ?? "?"})`;
  if (!b.stale) {
    return `Evidence against the branch: no commit on ${b.branch} after ${ref} other than the driver's own [auto-build] commits.`;
  }
  const n = b.commits_after.length;
  return (
    `Evidence against the branch: stale — ${n} commit${n === 1 ? "" : "s"} on ${b.branch} after ${ref} ` +
    `${n === 1 ? "does" : "do"} not carry [auto-build]: made after the last recorded review, so every recorded gate reads stale.`
  );
}

/** The three /review-decide choices and what each does. Source:
 *  adapters/claude-code/.claude/commands/review-decide.md and FR-9. */
export const REVIEW_DECIDE_EFFECT: Record<string, string> = {
  approve: "the phase is accepted on a bypass that every report names",
  reject: "the run is aborted; the branch and the ledger are kept",
  retry: "the review loop runs again",
};

export const NOTHING_TO_DECIDE =
  "Nothing needs a decision: the run is not parked, paused at a milestone or terminated.";

/** The decision panel's headline. */
export function decisionHeadline(d: ReviewDecision): string {
  const phase = d.phase !== null ? ` (phase ${d.phase})` : "";
  const at = d.at ? ` at ${formatAt(d.at)}` : "";
  switch (d.kind) {
    case "parked":
      return `Parked on ${d.reason ?? "an unrecorded reason"}${phase}${at}`;
    case "milestone":
      return `Paused at a milestone${d.phase !== null ? ` after phase ${d.phase}` : ""}${at}`;
    default:
      return `Terminated: ${d.reason ?? "no reason recorded"}${phase}${at}`;
  }
}

/** Whether --resume can continue an escalation, as it recorded it. */
export function resumableLine(e: ReviewEscalation): string {
  if (e.resumable === true)
    return "--resume can continue it once it is resolved";
  if (e.resumable === false) return "--resume cannot continue it";
  return "the escalation does not say whether --resume can continue it";
}

/** For a termination, what its record says; the run report says the rest. */
export function terminationResumeLine(d: ReviewDecision): string {
  if (d.resumable === true)
    return "The termination record says the run can be resumed with --resume; the run report says how.";
  if (d.resumable === false)
    return "The termination record says the run cannot be resumed; the run report says why.";
  return "The termination record does not say whether the run can be resumed; read the run report.";
}

/** The three choices of an open review breaker: the command to copy and its effect. */
export function reviewDecideRows(
  e: ReviewEscalation,
): { command: string; effect: string }[] {
  if (!e.review_decide) return [];
  return e.review_decide.choices.map((c) => ({
    command: `${e.review_decide!.command} ${c}`,
    effect: REVIEW_DECIDE_EFFECT[c] ?? "see the review-decide command",
  }));
}

export interface GateGroup {
  anchor: string;
  title: string;
  phase: number | null;
  gates: ReviewGate[];
}

/** Phase gates by phase, in the record's order, then the run's own gates. */
export function gatesByPhase(r: RunReview): GateGroup[] {
  const groups: GateGroup[] = [];
  // One group per phase number: a repeated entry would repeat its gates
  // and emit a duplicate HTML id.
  const seen = new Set<number | null>();
  for (const p of r.phases) {
    if (seen.has(p.n)) continue;
    seen.add(p.n);
    const gates = r.gates.filter((g) => g.phase !== null && g.phase === p.n);
    groups.push({
      anchor: phaseAnchor(p.n),
      title: `Phase ${p.n ?? "?"}: ${p.title ?? "untitled"}`,
      phase: p.n,
      gates,
    });
  }
  // A phase gate whose phase the record lists no entry for is still shown.
  const orphans = r.gates.filter((g) => g.phase !== null && !seen.has(g.phase));
  for (const n of [...new Set(orphans.map((g) => g.phase as number))]) {
    groups.push({
      anchor: phaseAnchor(n),
      title: `Phase ${n}`,
      phase: n,
      gates: orphans.filter((g) => g.phase === n),
    });
  }
  const run = r.gates.filter((g) => g.phase === null);
  if (run.length)
    groups.push({
      anchor: "gates-run",
      title: "The run",
      phase: null,
      gates: run,
    });
  return groups;
}

/** The phases listed under "since the last human checkpoint" (FR-6). */
export function phasesSince(r: RunReview): ReviewPhase[] {
  return r.phases.filter((p) => p.since_checkpoint);
}

export function lastCheckpointLine(r: RunReview): string {
  const cp = r.checkpoints.find((c) => c.id === r.last_checkpoint);
  if (!cp) return `The last human checkpoint is ${r.last_checkpoint}.`;
  return `The last human checkpoint is ${cp.id} at ${formatAt(cp.at)}: ${cp.text ?? "no text recorded"}.`;
}

/** "done, finished 2026-12-20 11:31:00 UTC" / "building, not finished" /
 *  "done, finish not recorded". */
export function phaseFinishLine(p: ReviewPhase): string {
  const status = p.status ?? "unknown status";
  if (p.status !== "done") return `${status}, not finished`;
  if (!p.finish_recorded || !p.finished_at)
    return `${status}, finish not recorded`;
  return `${status}, finished ${formatAt(p.finished_at)}`;
}

/** "1f0c3a9e5b7d → 3b2c4d5e6f70" or what is missing. */
export function commitRangeLine(p: ReviewPhase): string {
  if (!p.base && !p.head) return "no commits recorded";
  return `${p.base ? shortSha(p.base) : "no base recorded"} → ${p.head ? shortSha(p.head) : "no later commit recorded"}`;
}

/** The changed files split so spec, plan and task edits stand out (FR-7);
 *  the reason instead when git could not answer. */
export function changedFileGroups(
  p: ReviewPhase,
): { spec: ChangedFile[]; other: ChangedFile[] } | { reason: string } {
  if (!p.changed_files)
    return {
      reason: p.changed_files_reason ?? "the changed files are not known",
    };
  return {
    spec: p.changed_files.filter((f) => f.spec),
    other: p.changed_files.filter((f) => !f.spec),
  };
}

/** The phase's test result for the "since" section: its tests gate's word. */
export function phaseTestsGate(
  r: RunReview,
  p: ReviewPhase,
): ReviewGate | null {
  return r.gates.find((g) => g.kind === "tests" && g.phase === p.n) ?? null;
}

export const REVIEWER_TEXT_NOTE =
  "Written by the reviewer model and shown as recorded; not a judgement of this page.";

/** "round 2 · reviewer deepseek · verdict FAIL · 2 open". */
export function findingsLine(p: ReviewPhase): string {
  const f = p.findings;
  if (!f) return "no findings file recorded";
  if (!f.readable) return `round ${f.round}: the findings file is unreadable`;
  const counts = Object.keys(f.counts)
    .sort()
    .map((k) => `${f.counts[k]} ${k}`)
    .join(", ");
  return [
    `round ${f.round}`,
    `reviewer ${f.reviewer_provider ?? "not recorded"}`,
    `verdict ${f.verdict ?? "not recorded"}`,
    counts || "no findings",
  ].join(" · ");
}

export function dispositionWord(d: string | null): string {
  return d ?? "open";
}

/** Where one evidence id points, or null when the record does not list it. */
export function evidenceEntry(r: RunReview, id: string): EvidenceEntry | null {
  return r.evidence.find((e) => e.id === id) ?? null;
}

/** The short name a link shows: the file name of its path. */
export function evidenceLinkLabel(r: RunReview, id: string): string {
  const e = evidenceEntry(r, id);
  return e ? (e.path.split("/").pop() ?? e.path) : id;
}

export function missingFileLine(path: string): string {
  return `${path} — file missing`;
}

/** "6 of 31 listed files are absent". */
export function evidenceSummary(r: RunReview): string {
  const absent = r.evidence.filter((e) => !e.exists).length;
  const n = r.evidence.length;
  return `${n} file${n === 1 ? "" : "s"} listed; ${absent} of them absent. A click shows a present file's text, as it is on disk.`;
}

export function evidenceSizeLine(e: {
  path: string;
  bytes: number;
  truncated: boolean;
}): string {
  const base = `${e.path} · ${e.bytes} byte${e.bytes === 1 ? "" : "s"}`;
  return e.truncated
    ? `${base} · cut at auto_build.evidence_max_bytes; the rest is on disk`
    : base;
}

/** Poll while the run has not concluded, as the Runs list does. */
export function shouldPollReview(r: RunReview | null): boolean {
  return !!r && !r.run.concluded;
}
