// Artifact composition for the visual gate (#239, increment C3 of #190 §6).
//
// The driver runs this harness and READS the artifact — an agent's or a
// model's self-report is not evidence. Everything that decides what the
// artifact SAYS lives here, in pure functions, for two reasons:
//
//   1. Every write path must produce the same shape. Thirteen call sites
//      each hand-building an object is how one of them ends up reporting a
//      pass it did not earn (which is exactly the bug this increment
//      closes).
//   2. The browser-dependent paths cannot run without Playwright, so the
//      only way to assert what they write is to make the composition
//      testable on its own.
//
// The gate's rules, enforced structurally rather than by convention:
//   - `passed` is COMPUTED from the criterion verdicts, never taken from a
//     caller or from the critic.
//   - criterion IDENTITY (fr, statement_sha, criterion) is echoed from the
//     driver's frozen request by THIS code. A critic supplies a verdict and
//     evidence and nothing else; identity it invented would be unverifiable.
//   - `skip` is legal only when the run is degraded; `unreached` is legal in
//     any mode, is always red, and is never waivable.

import * as fs from 'node:fs';

export type Verdict = 'pass' | 'fail' | 'skip' | 'unreached';
export type Mode = 'full' | 'degraded';

/** One criterion as the DRIVER froze it. The harness never invents these. */
export interface FrozenCriterion {
  fr: string;
  statement_sha: string;
  criterion: string;
}

/** The driver's request document, handed over as CCT_VISUAL_REQUEST. */
export interface VisualRequest {
  criteria: FrozenCriterion[];
  url?: string;
  designMdPath?: string;
}

export interface CriterionResult extends FrozenCriterion {
  verdict: Verdict;
  evidence: string;
}

export interface Feedback {
  passed: boolean;
  mode: Mode;
  skipped: string[];
  source: string;
  critiqueSummary: string;
  actionableFixes: string[];
  criteria: CriterionResult[];
  localConsistency?: LocalConsistency;
  parity?: Parity;
}

// #573: the "Local consistency" rubric item. A standalone run that was told
// which routes the phase changed (CHANGED_ROUTES) pairs each one's render at
// the phase base with its render now, and the critic compares the changed
// regions with the components already on the screen.
export type Severity = 'Blocker' | 'High' | 'Medium' | 'Nitpick';
export const SEVERITIES: readonly Severity[] = ['Blocker', 'High', 'Medium', 'Nitpick'];
/** The severities that fail the run unless the difference is a recorded DESIGN.md change. */
export const FAILING_SEVERITIES: readonly Severity[] = ['Blocker', 'High'];

/** `pending` is written only to critique-request.json, never to the feedback artifact. */
export type LocalStatus = 'pending' | 'checked' | 'unjudged' | 'skipped' | 'not-applicable';

/** `new`: the base answered the route with a status of 400 or above. */
export type LocalRoute =
  | {
      route: string;
      state: 'compared';
      /** Absolute path of the PNG rendered from the phase base (OUT_DIR/before/). */
      before: string;
      /** Absolute path of the PNG rendered from this phase, at the same breakpoint. */
      after: string;
    }
  | { route: string; state: 'new' };

export interface LocalFinding {
  route: string;
  severity: Severity;
  finding: string;
  designChange: boolean;
}

export interface LocalConsistency {
  status: LocalStatus;
  /** Human-readable explanation of `status`; empty for `pending`. */
  reason: string;
  routes: LocalRoute[];
  findings: LocalFinding[];
}

// #572: parity mode. A standalone run given REFERENCE_DIR compares each
// screenshot that has a reference with it, pixel by pixel (a signal), and
// the critic scores the structure of one comparison per route (the gate).

/** `pending` is written only to critique-request.json, never to the feedback artifact. */
export type ParityStatus = 'pending' | 'checked' | 'unjudged';

export interface ParityComparison {
  route: string;
  width: number;
  /** Absolute path of the reference image. */
  reference: string;
  /** Absolute path of the screenshot, as screenshots[].file. */
  screenshot: string;
  /** Absolute path of the diff image under OUT_DIR/parity/. */
  diff: string;
  /** 0 to 100, two decimals. A signal, never a gate (FR-11). */
  pixelScore: number;
  referenceSize: { width: number; height: number };
  screenshotSize: { width: number; height: number };
  sizeMismatch: boolean;
  /** The comparison the critic scores for this route: its widest with a reference. */
  judged: boolean;
}

export interface ParityScore {
  route: string;
  /** Whole number, 0 to 100. */
  structuralScore: number;
  differences: string[];
  tokenConflicts: string[];
}

export interface Parity {
  status: ParityStatus;
  /** Human-readable explanation of `status`; empty for `pending`. */
  reason: string;
  threshold: number;
  pixelTolerance: number;
  comparisons: ParityComparison[];
  scores: ParityScore[];
}

/**
 * Read the driver's request. Absent (manual/standalone use) → null, and the
 * harness still writes a well-formed artifact with no criteria. A present
 * but unreadable/malformed request is an ERROR, not a silent fallback: the
 * driver believes it asked a question, and answering a different one would
 * be the same class of lie this increment exists to stop.
 */
export function loadRequest(path?: string): VisualRequest | null {
  if (!path) return null;
  const raw = fs.readFileSync(path, 'utf-8');
  const req = JSON.parse(raw) as VisualRequest;
  if (!Array.isArray(req?.criteria) || req.criteria.length === 0) {
    throw new Error(`visual request ${path} carries no criteria`);
  }
  for (const c of req.criteria) {
    if (
      !c ||
      typeof c.fr !== 'string' ||
      typeof c.statement_sha !== 'string' ||
      typeof c.criterion !== 'string'
    ) {
      throw new Error(`visual request ${path} has a malformed criterion entry`);
    }
  }
  return req;
}

/**
 * Answer every frozen criterion the same way — the shape a run takes when it
 * ended before the critic could judge them individually (degraded, or one of
 * the fail-fast aborts). Identity comes from the request; the caller supplies
 * only the verdict and the reason.
 */
export function uniformCriteria(
  req: VisualRequest | null,
  verdict: Verdict,
  evidence: string,
): CriterionResult[] {
  if (!req) return [];
  return req.criteria.map((c) => ({ ...c, verdict, evidence }));
}

/**
 * Adopt a critic's per-criterion answers POSITIONALLY, keeping the driver's
 * identities. The critic is asked to return one entry per criterion in the
 * order given; anything it says about `fr` or `statement_sha` is discarded,
 * because a critic that could name identities could also invent them.
 * Returns null when the answer does not line up — the caller then fails the
 * run rather than guessing.
 */
export function adoptCriticVerdicts(
  req: VisualRequest | null,
  answers: unknown,
): CriterionResult[] | null {
  if (!req) return null;
  if (!Array.isArray(answers) || answers.length !== req.criteria.length)
    return null;
  const out: CriterionResult[] = [];
  for (let i = 0; i < req.criteria.length; i++) {
    const a = answers[i] as { verdict?: unknown; evidence?: unknown };
    // A critic may only PASS or FAIL: `skip` and `unreached` describe what
    // the harness did or did not run, which the critic cannot know.
    if (!a || (a.verdict !== 'pass' && a.verdict !== 'fail')) return null;
    const evidence =
      typeof a.evidence === 'string' && a.evidence.length > 0
        ? a.evidence
        : '(critic gave no evidence)';
    out.push({ ...req.criteria[i], verdict: a.verdict, evidence });
  }
  return out;
}

/**
 * Adopt the critic's local-consistency findings (FR-12). The answer must be
 * a list, and every entry must name a COMPARED route, one of the four
 * severities, a non-empty finding and a boolean designChange. Anything else
 * returns null and the caller fails the run: a finding the harness cannot
 * place is not one it may silently drop.
 */
export function adoptLocalFindings(
  routes: LocalRoute[],
  answers: unknown,
): LocalFinding[] | null {
  if (!Array.isArray(answers)) return null;
  const compared = new Set(routes.filter((r) => r.state === 'compared').map((r) => r.route));
  const out: LocalFinding[] = [];
  for (const a of answers as { route?: unknown; severity?: unknown; finding?: unknown; designChange?: unknown }[]) {
    if (!a || typeof a !== 'object') return null;
    if (typeof a.route !== 'string' || !compared.has(a.route)) return null;
    if (!SEVERITIES.includes(a.severity as Severity)) return null;
    if (typeof a.finding !== 'string' || a.finding.trim().length === 0) return null;
    if (typeof a.designChange !== 'boolean') return null;
    out.push({ route: a.route, severity: a.severity as Severity, finding: a.finding, designChange: a.designChange });
  }
  return out;
}

const MAX_STRUCTURAL_SCORE = 100;

function isTextList(v: unknown): v is string[] {
  return Array.isArray(v) && v.every((t) => typeof t === 'string' && t.trim().length > 0);
}

/**
 * Adopt the critic's parity scores (FR-16). The answer must be a list with
 * exactly one entry for each route that has a judged comparison, each with a
 * whole-number structuralScore from 0 to 100 and two lists of non-empty
 * strings. Anything else returns null and the caller fails the run, parity
 * unjudged. Scores come back in the order of the judged comparisons.
 */
export function adoptParityScores(
  comparisons: ParityComparison[],
  answers: unknown,
): ParityScore[] | null {
  if (!Array.isArray(answers)) return null;
  const judged = [...new Set(comparisons.filter((c) => c.judged).map((c) => c.route))];
  if (answers.length !== judged.length) return null;
  const byRoute = new Map<string, ParityScore>();
  for (const a of answers as {
    route?: unknown; structuralScore?: unknown; differences?: unknown; tokenConflicts?: unknown;
  }[]) {
    if (!a || typeof a !== 'object') return null;
    if (typeof a.route !== 'string' || !judged.includes(a.route) || byRoute.has(a.route)) return null;
    const score = a.structuralScore;
    if (typeof score !== 'number' || !Number.isInteger(score) || score < 0 || score > MAX_STRUCTURAL_SCORE) {
      return null;
    }
    if (!isTextList(a.differences) || !isTextList(a.tokenConflicts)) return null;
    byRoute.set(a.route, {
      route: a.route,
      structuralScore: score,
      differences: [...a.differences],
      tokenConflicts: [...a.tokenConflicts],
    });
  }
  return judged.map((r) => byRoute.get(r)!);
}

// FR-18: an unjudged item, or a route whose structural score is below the
// threshold, fails the run. A token conflict does not.
function parityFails(p: Parity): boolean {
  return p.status === 'unjudged' || p.scores.some((s) => s.structuralScore < p.threshold);
}

// FR-14: an unjudged item, or a Blocker/High finding that is not a recorded
// DESIGN.md change, fails the run.
function localFails(lc: LocalConsistency): boolean {
  return (
    lc.status === 'unjudged' ||
    lc.findings.some((f) => FAILING_SEVERITIES.includes(f.severity) && !f.designChange)
  );
}

/**
 * Compose the artifact. `passed` is derived from the criteria whenever there
 * are any, so no call site can report a pass beside a skipped or unreached
 * criterion; with no request (standalone use) it falls back to the caller's
 * own claim.
 */
export function composeFeedback(input: {
  passed: boolean;
  mode: Mode;
  skipped?: string[];
  source: string;
  critiqueSummary: string;
  actionableFixes?: string[];
  criteria?: CriterionResult[];
  localConsistency?: LocalConsistency;
  parity?: Parity;
}): Feedback {
  const criteria = input.criteria ?? [];
  const skipped = input.skipped ?? [];
  const lc = input.localConsistency;
  const parity = input.parity;
  if (lc && criteria.length > 0) {
    // A driver run ignores CHANGED_ROUTES (FR-4): its gate reads a closed
    // list of top-level keys, so the two must never meet in one artifact.
    throw new Error('localConsistency cannot be reported beside driver criteria');
  }
  if (lc && lc.status === 'pending') {
    throw new Error('localConsistency "pending" belongs in the request, not in the feedback artifact');
  }
  if (lc && lc.status !== 'checked' && lc.findings.length > 0) {
    // Only a critic's judgement produces findings (FR-12); a skipped,
    // not-applicable or unjudged item carrying one would fail the run
    // for a check that never ran.
    throw new Error(`localConsistency "${lc.status}" cannot carry findings; only "checked" does`);
  }
  if (parity && criteria.length > 0) {
    // FR-20: a driver run ignores REFERENCE_DIR; its gate reads a closed
    // list of top-level keys.
    throw new Error('parity cannot be reported beside driver criteria');
  }
  if (parity && parity.status === 'pending') {
    throw new Error('parity "pending" belongs in the request, not in the feedback artifact');
  }
  if (parity && parity.status !== 'checked' && parity.scores.length > 0) {
    // Only a critic's accepted answer produces scores (FR-17).
    throw new Error(`parity "${parity.status}" cannot carry scores; only "checked" does`);
  }
  if (input.mode === 'full' && skipped.length > 0) {
    throw new Error('mode "full" cannot declare skipped checks — say degraded');
  }
  if (input.mode === 'degraded' && skipped.length === 0) {
    throw new Error('mode "degraded" must name what was skipped');
  }
  if (input.mode === 'full' && criteria.some((c) => c.verdict === 'skip')) {
    throw new Error('a "skip" verdict is only legal when the run is degraded');
  }
  const fixes = [...(input.actionableFixes ?? [])];
  // FR-15: the coding agent reads actionableFixes; a recorded design change
  // is reported under localConsistency.findings only.
  for (const f of lc?.findings ?? []) {
    if (!f.designChange) fixes.push(`[${f.severity}] Local consistency ${f.route}: ${f.finding}`);
  }
  // FR-19: the differences of a route below the threshold are for the coding
  // agent; token conflicts and the differences of a passing route are
  // reported under parity only.
  if (parity) {
    for (const sc of parity.scores) {
      if (sc.structuralScore >= parity.threshold) continue;
      if (sc.differences.length === 0) {
        fixes.push(`Parity ${sc.route}: structural score ${sc.structuralScore} is below the threshold ${parity.threshold}.`);
      }
      for (const d of sc.differences) {
        fixes.push(`Parity ${sc.route} (structural score ${sc.structuralScore}, threshold ${parity.threshold}): ${d}`);
      }
    }
  }
  const out: Feedback = {
    passed:
      criteria.length > 0
        ? criteria.every((c) => c.verdict === 'pass')
        : input.passed && !(lc && localFails(lc)) && !(parity && parityFails(parity)),
    mode: input.mode,
    skipped,
    source: input.source,
    critiqueSummary: input.critiqueSummary,
    actionableFixes: fixes,
    criteria,
  };
  // Written only when given, so an artifact without the item is the one
  // written before it existed (FR-2).
  if (lc) out.localConsistency = lc;
  if (parity) out.parity = parity;
  return out;
}
