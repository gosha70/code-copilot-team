// UI-Enhancement Harness — orchestrator.
//
// Deterministic parts (identical for every copilot): boot check, screenshot per
// breakpoint, axe-core a11y gate, anti-slop rubric. Pluggable CRITIC:
//   --critic=agent  (default) → emit screenshots + request; the driving agent
//                                (e.g. Claude Code visual-reviewer) reads the PNGs
//                                and decides. Runner exits 0 after emitting.
//   --critic=vision           → call a vision LLM over HTTPS (no SDK), parse a
//                                JSON verdict, gate via exit code.
//
// Config via env: DEV_URL, ROUTES (csv), BREAKPOINTS (csv), DESIGN_MD, OUT_DIR,
// CRITIC, VISION_MODEL, ANTHROPIC_API_KEY (or VISION_API_KEY + VISION_API_URL),
// for the Local consistency item CHANGED_ROUTES (csv), BASE_URL, PHASE_SCOPE,
// and for parity mode REFERENCE_DIR, PARITY_THRESHOLD.
import type { Browser, Page, Response as PageResponse } from 'playwright';
import { runAccessibilityAudit } from './audit.js';
import { runRubricChecks } from './rubric.js';
import {
  loadRequest, uniformCriteria, adoptCriticVerdicts, composeFeedback, adoptLocalFindings, adoptParityScores,
  type VisualRequest, type Mode, type CriterionResult, type Feedback,
  type LocalConsistency, type LocalRoute, type Parity, type ParityComparison,
} from './feedback.js';
import { decodePng, encodePng, diffPixels, referenceName, PIXEL_TOLERANCE, type Rgba } from './parity.js';
import * as fs from 'node:fs';
import * as path from 'node:path';

// #239 C3: when the DRIVER runs this harness it hands over a frozen
// request (criteria + browser base + design path). Its presence is what
// makes this a gate rather than a developer convenience — every artifact
// then answers those criteria, and identity is echoed from here, never
// from a critic. Read FIRST, because the driver's values OUTRANK the
// ambient environment below.
const VISUAL_REQUEST: VisualRequest | null = loadRequest(process.env.CCT_VISUAL_REQUEST);

// The browser base and the design bar are DRIVER-OWNED under a request:
// the frozen url is validated same-origin with the app the driver
// launched, and an ambient DEV_URL winning would point the harness at a
// different instance while every path in the report still looked right
// (the exact substitution FR-12 exists to prevent). Env remains the
// source only for standalone/developer use.
const DEV_URL = VISUAL_REQUEST?.url || process.env.DEV_URL || 'http://localhost:3000';
const ROUTES = (process.env.ROUTES || '/').split(',').map((r) => r.trim()).filter(Boolean);
const BREAKPOINTS = (process.env.BREAKPOINTS || '375,768,1440')
  .split(',').map((n) => parseInt(n.trim(), 10)).filter((n) => n > 0);
const OUT_DIR = path.resolve(process.env.OUT_DIR || 'tmp/ui-review');
const DESIGN_MD = path.resolve(VISUAL_REQUEST?.designMdPath || process.env.DESIGN_MD || 'DESIGN.md');
const CRITIC = (process.env.CRITIC || 'agent').toLowerCase();
const FEEDBACK = path.join(OUT_DIR, 'critique-feedback.json');
const REQUEST = path.join(OUT_DIR, 'critique-request.json');
const NAV_TIMEOUT_MS = 20000;
const SETTLE_MS = 400;
const VIEWPORT_HEIGHT_RATIO = 1.6;
// Today's limit on after images per critic call. Each compared route's
// before/after pair is always sent (FR-10) and takes one slot from the
// other after images; with more compared routes than this, only the pairs go.
const MAX_CRITIC_AFTER_IMAGES = 6;

// #573 Local consistency. With CHANGED_ROUTES unset or empty the item is
// off and every artifact is the one written before it existed (FR-2).
const REDESIGN_SCOPE = 'redesign';
const BEFORE_DIR = path.join(OUT_DIR, 'before');
// One before image per changed route, at the widest configured breakpoint:
// the properties compared do not depend on the breakpoint.
const BEFORE_WIDTH = Math.max(...BREAKPOINTS);
// The statuses that say the base did not have the route. Any other error
// status says nothing about the route, so it fails the run (FR-6).
const MISSING_AT_BASE_STATUSES: readonly number[] = [404, 410];
const HTTP_ERROR_STATUS = 400;
// The names shotLabel gives: the only files the harness writes in BEFORE_DIR.
const SHOT_FILE = /__\d+\.png$/;
const CHANGED_ROUTES_ENV = [...new Set(
  (process.env.CHANGED_ROUTES || '').split(',').map((r) => r.trim()).filter(Boolean),
)];
const BASE_URL_ENV = (process.env.BASE_URL || '').trim();
const PHASE_SCOPE_ENV = (process.env.PHASE_SCOPE || '').trim();
// FR-4: the driver-owned gate reads a closed artifact, so a driver run
// ignores all three and says so.
const LOCAL_IGNORED =
  VISUAL_REQUEST !== null && (CHANGED_ROUTES_ENV.length > 0 || BASE_URL_ENV !== '' || PHASE_SCOPE_ENV !== '');
const CHANGED_ROUTES = VISUAL_REQUEST ? [] : CHANGED_ROUTES_ENV;
const BASE_URL = VISUAL_REQUEST ? '' : BASE_URL_ENV;
const PHASE_SCOPE = VISUAL_REQUEST ? '' : PHASE_SCOPE_ENV;

// #572 parity mode. With REFERENCE_DIR unset or empty it is off and every
// artifact and request is the one written before it existed (FR-2).
const DEFAULT_PARITY_THRESHOLD = 80;
const MAX_PARITY_THRESHOLD = 100;
const PARITY_DIR = path.join(OUT_DIR, 'parity');
// The names compareWithReferences gives: the only files the harness writes in PARITY_DIR.
const DIFF_FILE = /__\d+\.diff\.png$/;
const REFERENCE_DIR_ENV = (process.env.REFERENCE_DIR || '').trim();
const PARITY_THRESHOLD_ENV = (process.env.PARITY_THRESHOLD || '').trim();
// FR-6: the driver-owned gate reads a closed artifact, so a driver run
// ignores both and says so in a line of its own.
const PARITY_IGNORED = VISUAL_REQUEST !== null && (REFERENCE_DIR_ENV !== '' || PARITY_THRESHOLD_ENV !== '');
const REFERENCE_DIR = VISUAL_REQUEST || !REFERENCE_DIR_ENV ? '' : path.resolve(REFERENCE_DIR_ENV);
// Today's answer budget, and the one with parity: the answer then carries a
// list per route, and a cut answer would read as unparseable.
const MAX_TOKENS = 1024;
const MAX_TOKENS_WITH_PARITY = 2048;

interface Reference { route: string; width: number; file: string; image: Rgba }
interface ParityConfig { threshold: number; references: Reference[] }
interface ConfigError { summary: string; fix: string }

function shotLabel(route: string, width: number): string {
  return `${route.replace(/\W+/g, '_') || 'root'}__${width}`;
}

// Origin and path, without the trailing slash and the query a server may add.
function pageAddress(url: string): string {
  const { origin, pathname } = new URL(url);
  return origin + pathname.replace(/\/+$/, '');
}

// #573 FR-7, #572 FR-10: remove what an earlier run wrote, and nothing else
// kept there.
function clearOwnFiles(dir: string, own: RegExp): void {
  if (!fs.existsSync(dir)) return;
  for (const name of fs.readdirSync(dir)) {
    if (own.test(name)) fs.rmSync(path.join(dir, name));
  }
}

// Whether two paths meet on disk, through links, `..` and letter case.
function isInside(dir: string, parent: string): boolean {
  if (!fs.existsSync(parent)) return false;
  const rel = path.relative(fs.realpathSync.native(parent), fs.realpathSync.native(dir));
  return rel !== '..' && !rel.startsWith(`..${path.sep}`) && !path.isAbsolute(rel);
}

// `full` only once a real browser is driving. Everything before that
// point could still degrade, so the mode is decided at each write.
function emit(
  fb: Parameters<typeof composeFeedback>[0],
): Feedback {
  const out = composeFeedback(fb);
  fs.mkdirSync(OUT_DIR, { recursive: true });
  fs.writeFileSync(FEEDBACK, JSON.stringify(out, null, 2));
  return out;
}

function writeFeedback(fb: Parameters<typeof composeFeedback>[0]): void {
  emit(fb);
}

// Write an artifact the composer already produced (the vision tail
// composes once, then decides). Re-composing it would be harmless but
// would run the invariant checks against their own output.
function writeComposed(out: Feedback): void {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  fs.writeFileSync(FEEDBACK, JSON.stringify(out, null, 2));
}

function fail(fb: Parameters<typeof composeFeedback>[0]): never {
  const out = emit(fb);
  console.error(`❌ ${out.source}: ${out.critiqueSummary}`);
  out.actionableFixes.forEach((f) => console.error(`   → ${f}`));
  process.exit(1);
}

// The three fail-fast aborts below end the run BEFORE the critic judges
// anything, in a run that legitimately launched a browser. `skip` is
// illegal in full mode and pass/fail would both claim an evaluation that
// never happened, so every frozen criterion is answered `unreached`:
// always red, never waivable by skip_is_failure.
function unreached(reason: string): CriterionResult[] {
  return uniformCriteria(VISUAL_REQUEST, 'unreached', reason);
}

// FR-3: refuse a Local consistency request the run could not honour,
// before any browser is launched. Null when the config is usable.
function localConfigError(): { summary: string; fix: string } | null {
  if (PHASE_SCOPE && PHASE_SCOPE !== REDESIGN_SCOPE) {
    return {
      summary: `PHASE_SCOPE=${PHASE_SCOPE} is not a known scope; the only value it takes is "${REDESIGN_SCOPE}".`,
      fix: `Set PHASE_SCOPE=${REDESIGN_SCOPE} when the phase restyles its screens as a whole, or unset PHASE_SCOPE.`,
    };
  }
  const unknown = CHANGED_ROUTES.filter((r) => !ROUTES.includes(r));
  if (unknown.length > 0) {
    return {
      summary: `CHANGED_ROUTES names ${unknown.join(', ')}, which ROUTES (${ROUTES.join(', ')}) does not render.`,
      fix: 'Add each changed route to ROUTES, or remove it from CHANGED_ROUTES.',
    };
  }
  if (CHANGED_ROUTES.length > 0 && PHASE_SCOPE !== REDESIGN_SCOPE && !BASE_URL) {
    return {
      summary: 'CHANGED_ROUTES is set but BASE_URL is empty: the before render of each changed route needs the app at the phase base.',
      fix: 'Start the app at the phase base (a throwaway git worktree on another port) and pass its address as BASE_URL, or unset CHANGED_ROUTES.',
    };
  }
  return null;
}

// FR-4, FR-5: refuse a parity request the run could not honour, before any
// browser is launched, in the order the spec lists. On success every present
// reference is already decoded, so the comparison step reads no file twice.
function parityConfig(): ParityConfig | ConfigError {
  const stat = fs.statSync(REFERENCE_DIR, { throwIfNoEntry: false });
  if (!stat?.isDirectory()) {
    return {
      summary: `REFERENCE_DIR=${REFERENCE_DIR_ENV} is not an existing directory (resolved to ${REFERENCE_DIR}).`,
      fix: 'Point REFERENCE_DIR at the directory that holds the reference images (<route>@<width>.png), or unset REFERENCE_DIR to turn parity off.',
    };
  }
  // The harness writes and removes files in these two.
  const own = [PARITY_DIR, BEFORE_DIR].find((dir) => isInside(REFERENCE_DIR, dir));
  if (own) {
    return {
      summary: `REFERENCE_DIR=${REFERENCE_DIR_ENV} lies in ${own}, where the harness writes and removes its own images.`,
      fix: 'Move the reference images to a directory of their own (for example design/reference/) and point REFERENCE_DIR at it.',
    };
  }
  let threshold = DEFAULT_PARITY_THRESHOLD;
  if (PARITY_THRESHOLD_ENV) {
    if (!/^\d+$/.test(PARITY_THRESHOLD_ENV) || Number(PARITY_THRESHOLD_ENV) > MAX_PARITY_THRESHOLD) {
      return {
        summary: `PARITY_THRESHOLD=${PARITY_THRESHOLD_ENV} is not a whole number from 0 to ${MAX_PARITY_THRESHOLD}.`,
        fix: `Set PARITY_THRESHOLD to a whole number from 0 to ${MAX_PARITY_THRESHOLD}, or unset it for the default of ${DEFAULT_PARITY_THRESHOLD}.`,
      };
    }
    threshold = Number(PARITY_THRESHOLD_ENV);
  }
  const routes = [...new Set(ROUTES)];
  const widths = [...new Set(BREAKPOINTS)];
  const owner = new Map<string, string>();
  const shotOwner = new Map<string, string>();
  for (const route of routes) {
    const name = referenceName(route, widths[0]);
    const other = owner.get(name);
    if (other !== undefined) {
      return {
        summary: `ROUTES ${other} and ${route} give the same reference name (${name} at ${widths[0]}px), so a reference could not tell them apart.`,
        fix: 'Review the two routes in separate runs, or drop one of them from ROUTES, so each reference file belongs to one route.',
      };
    }
    owner.set(name, route);
    // /x/ and /x- have their own references but one screenshot between them.
    const label = shotLabel(route, widths[0]);
    const shotOther = shotOwner.get(label);
    if (shotOther !== undefined) {
      return {
        summary: `ROUTES ${shotOther} and ${route} give the same screenshot name (${label}.png at ${widths[0]}px), so one would be compared with the other's screenshot.`,
        fix: 'Review the two routes in separate runs, or drop one of them from ROUTES, so each screenshot belongs to one route.',
      };
    }
    shotOwner.set(label, route);
  }
  // One listing serves the presence check and FR-5's warning, so both use
  // the exact file names, whatever the file system's case rules.
  const listing = fs.readdirSync(REFERENCE_DIR);
  const present = new Set(listing);
  const expected = routes.flatMap((route) => widths.map((width) => ({ route, width, name: referenceName(route, width) })));
  const expectedNames = new Set(expected.map((e) => e.name));
  const unused = listing.filter((f) => /\.png$/i.test(f) && !expectedNames.has(f));
  if (unused.length > 0) {
    console.warn(`⚠️  REFERENCE_DIR holds ${unused.length} PNG file(s) that are the reference of no configured route and breakpoint: ${unused.join(', ')}.`);
  }
  const found = expected.filter((e) => present.has(e.name));
  if (found.length === 0) {
    const example = referenceName(routes[0] ?? '/', Math.max(...widths));
    return {
      summary: `REFERENCE_DIR=${REFERENCE_DIR} holds no reference for any route in ROUTES (${routes.join(', ')}) at any breakpoint in BREAKPOINTS (${widths.join(', ')}).`,
      fix: `Save each reference as <REFERENCE_DIR>/<name>@<width>.png (for example ${example}), or unset REFERENCE_DIR to turn parity off.`,
    };
  }
  const references: Reference[] = [];
  for (const e of found) {
    const file = path.join(REFERENCE_DIR, e.name);
    try {
      references.push({ route: e.route, width: e.width, file, image: decodePng(fs.readFileSync(file)) });
    } catch (err) {
      return {
        summary: `The reference ${file} cannot be used: ${(err as Error).message}.`,
        fix: `Save ${file} as an 8-bit RGB or RGBA PNG without interlacing, captured at the breakpoint width, or remove it from REFERENCE_DIR.`,
      };
    }
  }
  return { threshold, references };
}

// FR-8, FR-9: compare each screenshot that has a reference with it and write
// its diff image. The widest comparison of each route is the judged one.
function compareWithReferences(
  cfg: ParityConfig,
  shots: { label: string; file: string }[],
  lc: LocalConsistency | undefined,
): Parity {
  const comparisons: ParityComparison[] = [];
  for (const ref of cfg.references) {
    const label = shotLabel(ref.route, ref.width);
    const shot = shots.find((s) => s.label === label);
    // Unreachable: every reference belongs to a configured route and breakpoint.
    if (!shot) throw new Error(`no screenshot for ${ref.route} @ ${ref.width}px`);
    let image: Rgba;
    let result: ReturnType<typeof diffPixels>;
    try {
      image = decodePng(fs.readFileSync(shot.file));
      result = diffPixels(image, ref.image, PIXEL_TOLERANCE);
    } catch (err) {
      fail({
        passed: false,
        mode: 'full',
        source: 'Harness (parity)',
        critiqueSummary: `The screenshot ${shot.file} cannot be compared with its reference ${ref.file}: ${(err as Error).message}.`,
        actionableFixes: ['Check that the reference shows the same screen at the same breakpoint, then re-run; the screenshot is written by the browser and should be an 8-bit RGB or RGBA PNG.'],
        localConsistency: unjudgedLocal(lc, 'The run stopped at the parity comparison, before the critic.'),
      });
    }
    const { pixelScore, sizeMismatch, diff } = result;
    const diffFile = path.join(PARITY_DIR, `${label}.diff.png`);
    fs.mkdirSync(PARITY_DIR, { recursive: true });
    fs.writeFileSync(diffFile, encodePng(diff));
    comparisons.push({
      route: ref.route,
      width: ref.width,
      reference: ref.file,
      screenshot: shot.file,
      diff: diffFile,
      pixelScore,
      referenceSize: { width: ref.image.width, height: ref.image.height },
      screenshotSize: { width: image.width, height: image.height },
      sizeMismatch,
      judged: false,
    });
  }
  for (const route of new Set(comparisons.map((c) => c.route))) {
    const own = comparisons.filter((c) => c.route === route);
    own.reduce((a, b) => (b.width > a.width ? b : a)).judged = true;
  }
  return { status: 'pending', reason: '', threshold: cfg.threshold, pixelTolerance: PIXEL_TOLERANCE, comparisons, scores: [] };
}

// A pending parity no critic scored is unjudged, and unjudged fails (FR-17, FR-18).
function unjudgedParity(p: Parity | undefined, reason: string): Parity | undefined {
  return p && { ...p, status: 'unjudged', reason };
}

// FR-5, FR-6: render each changed route from the phase base at the widest
// breakpoint. A route the base answers with 404 or 410 is new. A base that
// cannot be reached, answers another error status or lands on another address
// did not answer for the route, and fails the run.
async function captureBefore(page: Page, shots: { label: string; file: string }[]): Promise<LocalRoute[]> {
  const routes: LocalRoute[] = [];
  await page.setViewportSize({ width: BEFORE_WIDTH, height: Math.round(BEFORE_WIDTH * VIEWPORT_HEIGHT_RATIO) });
  for (const route of CHANGED_ROUTES) {
    const url = BASE_URL.replace(/\/$/, '') + route;
    const failBase = (critiqueSummary: string, fix: string): never => fail({
      passed: false,
      mode: 'full',
      source: 'Harness (Local consistency)',
      critiqueSummary,
      actionableFixes: [fix],
    });
    let res: PageResponse | null = null;
    try {
      res = await page.goto(url, { waitUntil: 'networkidle', timeout: NAV_TIMEOUT_MS });
    } catch {
      failBase(
        `Could not load ${url}. Is the app at the phase base running at BASE_URL=${BASE_URL}?`,
        'Start the app at the phase base and pass its address as BASE_URL, then re-run.',
      );
    }
    // A null response is a navigation Playwright reports without one: loaded.
    const status = res?.status() ?? 0;
    if (MISSING_AT_BASE_STATUSES.includes(status)) {
      routes.push({ route, state: 'new' });
      continue;
    }
    if (status >= HTTP_ERROR_STATUS) {
      failBase(
        `The app at the phase base (BASE_URL=${BASE_URL}) answered ${route} with HTTP ${status}, so there is no before render to compare.`,
        `Make the app at BASE_URL serve ${route} without an error or a sign-in, then re-run.`,
      );
    }
    await page.waitForTimeout(SETTLE_MS);
    // Read after the settle wait: a client-side redirect counts too.
    const landed = pageAddress(page.url());
    if (landed !== pageAddress(url)) {
      failBase(
        `The app at the phase base (BASE_URL=${BASE_URL}) sent ${route} to ${landed}, so there is no before render of ${route} to compare.`,
        `Make the app at BASE_URL serve ${route} itself (a sign-in or the app's own configured address can redirect it). If ${route} only redirects, name the route it leads to in ROUTES and CHANGED_ROUTES; if it is new in this phase, leave it out of CHANGED_ROUTES.`,
      );
    }
    const label = shotLabel(route, BEFORE_WIDTH);
    const before = path.join(BEFORE_DIR, `${label}.png`);
    fs.mkdirSync(BEFORE_DIR, { recursive: true });
    await page.screenshot({ path: before, fullPage: true });
    const after = shots.find((s) => s.label === label)?.file;
    // Unreachable while CHANGED_ROUTES ⊆ ROUTES and BEFORE_WIDTH is a
    // configured breakpoint; never pair a before with no after.
    if (!after) throw new Error(`no after screenshot for ${route} @ ${BEFORE_WIDTH}px`);
    routes.push({ route, state: 'compared', before, after });
  }
  return routes;
}

// The item's value for every artifact written after the capture step
// (FR-13), and for critique-request.json (FR-9). Undefined: the item is off.
function localConsistencyFor(routes: LocalRoute[]): LocalConsistency | undefined {
  if (CHANGED_ROUTES.length === 0) return undefined;
  if (PHASE_SCOPE === REDESIGN_SCOPE) {
    return {
      status: 'skipped',
      reason: `PHASE_SCOPE=${REDESIGN_SCOPE}: the phase declares a redesign scope, so nothing was rendered from the phase base.`,
      routes: [],
      findings: [],
    };
  }
  if (!routes.some((r) => r.state === 'compared')) {
    return {
      status: 'not-applicable',
      reason: 'Every changed route was new at the phase base (BASE_URL answered it with 404 or 410).',
      routes,
      findings: [],
    };
  }
  return { status: 'pending', reason: '', routes, findings: [] };
}

// A pending item no critic judged is unjudged, and unjudged fails (FR-14).
// skipped and not-applicable carry through unchanged.
function unjudgedLocal(lc: LocalConsistency | undefined, reason: string): LocalConsistency | undefined {
  return lc && lc.status === 'pending' ? { ...lc, status: 'unjudged', reason } : lc;
}

// Never auto-install. Dynamic import so a missing `playwright` *package* (not
// just missing browsers) degrades instead of crashing the module at load.
async function launchBrowser(): Promise<Browser | null> {
  try {
    const { chromium } = await import('playwright');
    return await chromium.launch({ headless: true });
  } catch {
    return null;
  }
}

// Degraded-mode substitute for the visual pass: a plain HTTP GET. The DOM rubric
// and screenshot critique both need a browser page, so they cannot run here.
async function httpSmoke(url: string): Promise<boolean> {
  try {
    const res = await fetch(url, { method: 'GET' });
    return res.status < 400;
  } catch {
    return false;
  }
}

async function main(): Promise<void> {
  fs.mkdirSync(OUT_DIR, { recursive: true });
  if (fs.existsSync(FEEDBACK)) fs.unlinkSync(FEEDBACK);
  if (CHANGED_ROUTES.length > 0) clearOwnFiles(BEFORE_DIR, SHOT_FILE);
  if (LOCAL_IGNORED) {
    console.warn('⚠️  CHANGED_ROUTES, BASE_URL and PHASE_SCOPE are ignored under a driver request (CCT_VISUAL_REQUEST): the driver-owned visual gate does not run Local consistency.');
  }
  if (PARITY_IGNORED) {
    console.warn('⚠️  REFERENCE_DIR and PARITY_THRESHOLD are ignored under a driver request (CCT_VISUAL_REQUEST): the driver-owned visual gate does not run parity mode.');
  }

  // CRITIC=agent emits a request for a human/agent to judge and exits 0
  // without ever producing a verdict artifact. Under a DRIVER request
  // that is not a mode, it is a missing capability — refuse by name
  // rather than exiting successfully with nothing to read.
  if (VISUAL_REQUEST && CRITIC === 'agent') {
    // Refuse BY NAME and write NOTHING. This mode produces a request for
    // a human reviewer, never a verdict artifact — so the honest signal
    // to a driver-owned gate is the ABSENCE of evidence, not a red
    // artifact that would imply the harness evaluated something. The
    // stale-artifact unlink above still ran, so a previous run's PASS
    // cannot be mistaken for this run's result.
    console.error('❌ Harness: CRITIC=agent cannot satisfy a driver-owned visual gate.');
    console.error('   → CRITIC=agent emits a request for a human/agent reviewer and exits; it never writes a verdict.');
    console.error('   → Run the gate with CRITIC=vision, or point verification.visual.command at a critic that answers the frozen criteria.');
    process.exit(1);
  }

  if (!fs.existsSync(DESIGN_MD)) {
    fail({
      passed: false,
      mode: 'degraded',
      skipped: ['screenshots', 'dom-rubric', 'critic'],
      source: 'Config',
      critiqueSummary: `Missing steering file ${DESIGN_MD}. The harness needs the DESIGN.md bundle.`,
      actionableFixes: ['Scaffold the ui-harness bundle (DESIGN.md + design/tokens.json) and re-run.'],
      criteria: uniformCriteria(VISUAL_REQUEST, 'unreached', `no DESIGN.md at ${DESIGN_MD} — nothing to judge the UI against`),
    });
  }
  const localError = localConfigError();
  if (localError) {
    fail({
      passed: false,
      mode: 'degraded',
      skipped: ['screenshots', 'dom-rubric', 'critic'],
      source: 'Config',
      critiqueSummary: localError.summary,
      actionableFixes: [localError.fix],
    });
  }
  let parityCfg: ParityConfig | undefined;
  if (REFERENCE_DIR) {
    const cfg = parityConfig();
    if ('summary' in cfg) {
      fail({
        passed: false,
        mode: 'degraded',
        skipped: ['screenshots', 'dom-rubric', 'critic'],
        source: 'Config',
        critiqueSummary: cfg.summary,
        actionableFixes: [cfg.fix],
      });
    }
    parityCfg = cfg;
    // Only now: a refused run must not have removed anything.
    clearOwnFiles(PARITY_DIR, DIFF_FILE);
  }
  const designMd = fs.readFileSync(DESIGN_MD, 'utf-8');

  const browser = await launchBrowser();
  if (!browser) {
    // Playwright unavailable → never auto-install. Fall back to an HTTP-200
    // smoke; the DOM rubric and screenshot critique are SKIPPED (need a browser).
    // A dead dev server still FAILS — SKIP must not become a false pass.
    const smokeUrl = DEV_URL.replace(/\/$/, '') + (ROUTES[0] || '/');
    const ok = await httpSmoke(smokeUrl);
    if (!ok) {
      fail({
        passed: false,
        mode: 'degraded',
        skipped: ['screenshots', 'dom-rubric', 'critic'],
        source: 'Harness (degraded, no Playwright)',
        critiqueSummary: `Playwright/Chromium unavailable AND HTTP smoke failed for ${smokeUrl}.`,
        actionableFixes: [`Start the dev server at ${DEV_URL}. Run \`npm run harness:init\` to enable the full visual review.`],
        criteria: uniformCriteria(VISUAL_REQUEST, 'unreached', `no browser AND the HTTP smoke failed for ${smokeUrl}`),
      });
    }
    console.warn(`⚠️  Playwright unavailable — HTTP smoke PASS for ${smokeUrl}; visual review + DOM rubric SKIPPED. Run \`npm run harness:init\` to enable.`);
    // THE hole this increment closes: an HTTP-200 smoke used to write
    // `passed: true` here, so an unattended run could ship UI nobody
    // looked at. The criteria it never evaluated are now `skip`, and
    // `passed` is derived from them — it can no longer say true.
    writeFeedback({
      passed: false,
      mode: 'degraded',
      skipped: ['screenshots', 'dom-rubric', 'critic'],
      source: 'Harness (degraded, no Playwright)',
      critiqueSummary: `Playwright/Chromium unavailable — HTTP smoke PASS for ${smokeUrl}; visual critique + DOM rubric SKIPPED.`,
      actionableFixes: [`Run \`npm run harness:init\` to install Chromium and enable the full visual review.`],
      criteria: uniformCriteria(VISUAL_REQUEST, 'skip', 'no browser available — the visual pass never ran (HTTP smoke only)'),
    });
    process.exit(0);
  }

  const shots: { label: string; file: string }[] = [];
  const rubricFlags: string[] = [];
  let localRoutes: LocalRoute[] = [];
  try {
    const page = await browser.newPage();
    for (const route of ROUTES) {
      const url = DEV_URL.replace(/\/$/, '') + route;
      for (const width of BREAKPOINTS) {
        await page.setViewportSize({ width, height: Math.round(width * VIEWPORT_HEIGHT_RATIO) });
        try {
          await page.goto(url, { waitUntil: 'networkidle', timeout: NAV_TIMEOUT_MS });
        } catch {
          fail({
            passed: false,
            mode: 'full',
            source: 'Harness',
            critiqueSummary: `Could not load ${url}. Is the dev server running at ${DEV_URL}?`,
            actionableFixes: [`Start the dev server, then re-run. Override the URL with DEV_URL=...`],
            criteria: unreached(`the run aborted before the critic: ${url} would not load`),
          });
        }
        await page.waitForTimeout(SETTLE_MS);

        // a11y gate — fail-fast, cheapest signal.
        const a11y = await runAccessibilityAudit(page);
        if (!a11y.passed) {
          fail({
            passed: false,
            mode: 'full',
            source: 'axe-core WCAG 2.2 AA gate',
            critiqueSummary: `${a11y.criticalCount} critical/serious a11y violations on ${route} @ ${width}px.`,
            actionableFixes: a11y.criticalIssues,
            // The abort's OWN reason travels as each criterion's evidence,
            // not just as actionableFixes: the driver's park message reads
            // per-criterion evidence, so a generic "the gate failed" would
            // tell the operator nothing about what to fix.
            criteria: unreached(
              `the run aborted before the critic: the a11y gate failed on ${route} @ ${width}px — ${a11y.criticalIssues.join('; ')}`,
            ),
          });
        }

        // Anti-slop rubric pre-filter.
        const rubric = await runRubricChecks(page);
        rubricFlags.push(...rubric.flags.map((f) => `${route}@${width}: ${f}`));
        if (!rubric.passed) {
          fail({
            passed: false,
            mode: 'full',
            source: 'Anti-slop rubric',
            critiqueSummary: `Hard anti-slop violation on ${route} @ ${width}px.`,
            actionableFixes: rubric.flags,
            criteria: unreached(
              `the run aborted before the critic: the anti-slop rubric failed on ${route} @ ${width}px — ${rubric.flags.join('; ')}`,
            ),
          });
        }

        const label = shotLabel(route, width);
        const file = path.join(OUT_DIR, `${label}.png`);
        await page.screenshot({ path: file, fullPage: true });
        shots.push({ label, file });
      }
    }
    // Only after every route passed its gates: a failing run renders
    // nothing from the base (FR-5).
    if (CHANGED_ROUTES.length > 0 && PHASE_SCOPE !== REDESIGN_SCOPE) {
      localRoutes = await captureBefore(page, shots);
    }
  } finally {
    await browser.close();
  }
  console.log(`📸 Captured ${shots.length} screenshot(s) across ${ROUTES.length} route(s) × ${BREAKPOINTS.length} breakpoint(s).`);
  if (rubricFlags.length) console.log(`⚠️  ${rubricFlags.length} advisory rubric flag(s) for the critic to weigh.`);
  const lc = localConsistencyFor(localRoutes);
  if (lc) console.log(`🔁 Local consistency: ${lc.status}${lc.reason ? ` (${lc.reason})` : ''}.`);
  // Only after every route passed its gates: a failing run compares nothing (FR-8).
  const parity = parityCfg ? compareWithReferences(parityCfg, shots, lc) : undefined;
  if (parity) {
    console.log(`🧩 Parity: ${parity.comparisons.length} comparison(s), pixel scores ${parity.comparisons.map((c) => `${c.route}@${c.width} ${c.pixelScore}`).join(', ')}; diff images in ${PARITY_DIR}.`);
  }

  if (CRITIC === 'agent') {
    // Developer-facing mode only — a driver-owned run already refused it
    // at entry. The driving agent is the critic: emit a request it can
    // act on and stop.
    fs.writeFileSync(REQUEST, JSON.stringify({
      designMdPath: DESIGN_MD, screenshots: shots, advisoryFlags: rubricFlags,
      ...(lc ? { localConsistency: lc } : {}),
      ...(parity ? { parity } : {}),
    }, null, 2));
    console.log(`✅ Gates passed. Screenshots + request written to ${OUT_DIR}. Agent critic must now read the PNGs and score against DESIGN.md.`);
    process.exit(0);
  }

  // Vision critic (tool-agnostic path).
  await visionCritique(designMd, shots, rubricFlags, lc, parity);
}

async function visionCritique(
  designMd: string,
  shots: { label: string; file: string }[],
  advisory: string[],
  lc: LocalConsistency | undefined,
  parity: Parity | undefined,
): Promise<void> {
  const apiKey = process.env.ANTHROPIC_API_KEY || process.env.VISION_API_KEY;
  const apiUrl = process.env.VISION_API_URL || 'https://api.anthropic.com/v1/messages';
  const model = process.env.VISION_MODEL || 'claude-sonnet-5';
  if (!apiKey) {
    console.warn('⚠️  CRITIC=vision but no API key (ANTHROPIC_API_KEY/VISION_API_KEY) — SKIP vision critique.');
    // Second silent-pass hole: this used to report `passed: true` for a
    // critique that never ran. Screenshots and the rubric DID run, so
    // only the critic is skipped.
    writeFeedback({
      passed: false,
      mode: 'degraded',
      skipped: ['critic'],
      source: 'Vision (skipped)',
      critiqueSummary: 'No API key — vision critique SKIPPED.',
      actionableFixes: ['Set ANTHROPIC_API_KEY (or VISION_API_KEY) so the critic can judge the screenshots.'],
      criteria: uniformCriteria(VISUAL_REQUEST, 'skip', 'no API key — the critic never judged this criterion'),
      localConsistency: unjudgedLocal(lc, 'No API key — no critic judged the before/after pairs.'),
      parity: unjudgedParity(parity, 'No API key — no critic scored the parity comparisons.'),
    });
    process.exit(0);
  }

  const image = (file: string) => ({
    type: 'image',
    source: { type: 'base64', media_type: 'image/png', data: fs.readFileSync(file).toString('base64') },
  });
  // FR-10: each compared route as a labelled before/after pair, then the
  // other after images in what is left of the limit. No pair: today's request.
  const pairs = lc?.status === 'pending'
    ? lc.routes.filter((r): r is Extract<LocalRoute, { state: 'compared' }> => r.state === 'compared')
    : [];
  const paired = new Set(pairs.map((p) => p.after));
  const pairContent = pairs.flatMap((p) => [
    { type: 'text', text: `Local consistency — route ${p.route} @ ${BEFORE_WIDTH}px — BEFORE (phase base)` },
    image(p.before),
    { type: 'text', text: `Local consistency — route ${p.route} @ ${BEFORE_WIDTH}px — AFTER (this phase)` },
    image(p.after),
  ]);
  // FR-13, FR-14: each judged comparison as its labelled reference and its
  // render; a render already sent as an AFTER image is pointed to, not resent.
  const judged = parity?.comparisons.filter((c) => c.judged) ?? [];
  const parityContent = judged.flatMap((c) => [
    { type: 'text', text: `Parity — route ${c.route} @ ${c.width}px — REFERENCE (the screen to match)` },
    image(c.reference),
    ...(paired.has(c.screenshot)
      ? [{ type: 'text', text: `Parity — route ${c.route} @ ${c.width}px — RENDER: the Local consistency AFTER image of this route above` }]
      : [{ type: 'text', text: `Parity — route ${c.route} @ ${c.width}px — RENDER (this run)` }, image(c.screenshot)]),
  ]);
  // The other screenshots fill what is left of the limit, counted over the
  // distinct screenshots already sent. With parity off this is #573's request.
  const sent = new Set([...paired, ...judged.map((c) => c.screenshot)]);
  const images = [
    ...pairContent,
    ...parityContent,
    ...shots
      .filter((s) => !sent.has(s.file))
      .slice(0, Math.max(0, MAX_CRITIC_AFTER_IMAGES - sent.size))
      .map((s) => image(s.file)),
  ];
  const criteriaBlock = VISUAL_REQUEST
    ? `\n\n=== CRITERIA (answer EVERY one, in this exact order) ===\n${VISUAL_REQUEST.criteria
        .map((c, i) => `${i + 1}. ${c.criterion}`)
        .join('\n')}\n=== END CRITERIA ===\n`
    : '';
  // FR-11: what the critic compares in each pair, and how it answers.
  const localBlock = pairs.length
    ? `\n\n=== LOCAL CONSISTENCY ===\nThis phase changed existing screens. For each route below you get its render at the phase base (BEFORE) and its render now (AFTER), at ${BEFORE_WIDTH}px, each image preceded by its label. Compare the new and changed regions of each AFTER with the neighbouring components that were already on the screen: surface treatment, type roles, spacing rhythm, iconography, chart palette. Report each inconsistency with a severity of Blocker, High, Medium or Nitpick. Set designChange to true only when the difference follows a change recorded in DESIGN.md above. Return an empty list when the changed regions match their neighbours.\nCompared routes: ${pairs.map((p) => p.route).join(', ')}\n=== END LOCAL CONSISTENCY ===\n`
    : '';
  // FR-15: structure scored apart from the DESIGN.md verdict; the tokens win.
  const parityBlock = judged.length
    ? `\n\n=== PARITY ===\nThis project gave reference images: screens the UI is meant to match. For each route below you get its REFERENCE and its RENDER, each preceded by its label. Score the structural parity of each render with its reference as a whole number from 0 to 100, on layout, hierarchy and content present, separately from your DESIGN.md verdict above. List what differs. Where the reference conflicts with a DESIGN.md token (colour, type, spacing, radius), the token is right: do not lower the score for it, and list the conflict under tokenConflicts. The pixel score below is the share of pixels that match within a tolerance of ${PIXEL_TOLERANCE} of 255; it is a signal that fonts and renderers disturb, not a verdict. Return one parity entry per route listed, with an empty list where nothing differs or conflicts.\nJudged comparisons:\n${judged
        .map((c) => `- ${c.route} @ ${c.width}px: pixel score ${c.pixelScore}${c.sizeMismatch ? ` (reference ${c.referenceSize.width}x${c.referenceSize.height}, render ${c.screenshotSize.width}x${c.screenshotSize.height})` : ''}`)
        .join('\n')}\n=== END PARITY ===\n`
    : '';
  const prompt = `You are an elite, hyper-critical frontend design auditor. Score these screenshots of a running UI STRICTLY against the project's committed design steering below. Look for "AI slop" tells (default accent, centered-card monotony, generic hero + 3 feature cards, emoji icons, no hierarchy, missing empty/loading states) and violations of the stated tokens, layout grammar, and Do/Don'ts.\n\n=== DESIGN.md ===\n${designMd}\n=== END ===\n\nAdvisory rubric flags from the deterministic pre-filter: ${advisory.length ? advisory.join('; ') : 'none'}.\n\nRespond with ONLY raw JSON: {"passed": boolean, "critiqueSummary": string, "actionableFixes": string[]${
    VISUAL_REQUEST
      ? ', "criteria": [{"verdict": "pass"|"fail", "evidence": string}]'
      : ''
  }${
    pairs.length
      ? ', "localConsistency": [{"route": string, "severity": "Blocker"|"High"|"Medium"|"Nitpick", "finding": string, "designChange": boolean}]'
      : ''
  }${
    judged.length
      ? ', "parity": [{"route": string, "structuralScore": integer 0-100, "differences": string[], "tokenConflicts": string[]}]'
      : ''
  }}. passed=false if it reads as generic/AI-generated or violates the steering.${
    VISUAL_REQUEST
      ? ` Return EXACTLY ${VISUAL_REQUEST.criteria.length} criteria entries, one per numbered criterion above, in the same order. Do NOT echo the criterion text or any identifier — only your verdict and the evidence you observed.`
      : ''
  }${criteriaBlock}${localBlock}${parityBlock}`;

  let text: string;
  try {
    const res = await fetch(apiUrl, {
      method: 'POST',
      headers: { 'content-type': 'application/json', 'x-api-key': apiKey, 'anthropic-version': '2023-06-01' },
      body: JSON.stringify({ model, max_tokens: judged.length ? MAX_TOKENS_WITH_PARITY : MAX_TOKENS, messages: [{ role: 'user', content: [{ type: 'text', text: prompt }, ...images] }] }),
    });
    if (!res.ok) throw new Error(`vision API ${res.status}: ${await res.text()}`);
    const data = (await res.json()) as { content: { text?: string }[] };
    text = (data.content.find((c) => c.text)?.text || '').trim();
  } catch (e) {
    console.warn(`⚠️  Vision critique failed (${(e as Error).message}) — SKIP.`);
    // THIRD silent-pass hole (found while rewiring, not in the original
    // catalogue): a failed vision CALL also reported `passed: true`.
    writeFeedback({
      passed: false,
      mode: 'degraded',
      skipped: ['critic'],
      source: 'Vision (error)',
      critiqueSummary: `Vision call failed: ${(e as Error).message}`,
      actionableFixes: ['Re-run once the vision endpoint is reachable.'],
      criteria: uniformCriteria(VISUAL_REQUEST, 'skip', `the critic call failed (${(e as Error).message}) — this criterion was never judged`),
      localConsistency: unjudgedLocal(lc, `The critic call failed (${(e as Error).message}).`),
      parity: unjudgedParity(parity, `The critic call failed (${(e as Error).message}).`),
    });
    process.exit(0);
  }

  let raw: { passed?: boolean; critiqueSummary?: string; actionableFixes?: string[]; criteria?: unknown; localConsistency?: unknown; parity?: unknown };
  try {
    raw = JSON.parse(text.replace(/^```json\s*|```$/g, ''));
  } catch {
    fail({
      passed: false,
      mode: 'full',
      source: 'Vision LLM aesthetic gate',
      critiqueSummary: `Critic returned unparseable output: ${text.slice(0, 200)}`,
      actionableFixes: ['Re-run the critic.'],
      criteria: unreached('the critic returned unparseable output, so no criterion received a verdict'),
      localConsistency: unjudgedLocal(lc, 'The critic returned unparseable output.'),
      parity: unjudgedParity(parity, 'The critic returned unparseable output.'),
    });
  }

  // Identity is OURS. The critic answered positionally; adoptCriticVerdicts
  // pairs each answer with the criterion the DRIVER froze and discards
  // anything the model said about fr/statement_sha. A critic that could
  // name identities could also invent them.
  let criteria: CriterionResult[] = [];
  if (VISUAL_REQUEST) {
    const adopted = adoptCriticVerdicts(VISUAL_REQUEST, raw.criteria);
    if (!adopted) {
      fail({
        passed: false,
        mode: 'full',
        source: 'Vision LLM aesthetic gate',
        critiqueSummary: `Critic did not answer all ${VISUAL_REQUEST.criteria.length} criteria with pass|fail verdicts.`,
        actionableFixes: ['Re-run the critic; every frozen criterion needs its own verdict and evidence.'],
        criteria: unreached('the critic\'s answer did not line up with the frozen criteria'),
      });
    }
    criteria = adopted;
  }

  // FR-12: the findings are adopted only when every entry can be placed.
  let local = lc;
  if (lc?.status === 'pending') {
    const findings = adoptLocalFindings(lc.routes, raw.localConsistency);
    if (!findings) {
      fail({
        passed: false,
        mode: 'full',
        source: 'Vision LLM aesthetic gate',
        critiqueSummary: 'Critic did not answer Local consistency with a list of findings, each naming a compared route, a severity (Blocker|High|Medium|Nitpick), a non-empty finding and a boolean designChange.',
        actionableFixes: ['Re-run the critic.'],
        localConsistency: unjudgedLocal(lc, 'The critic\'s Local consistency answer was refused.'),
        parity: unjudgedParity(parity, 'The critic\'s Local consistency answer was refused, so its answer was not adopted.'),
      });
    }
    local = {
      ...lc,
      status: 'checked',
      reason: `${pairs.length} compared route(s) judged against their render at the phase base.`,
      findings,
    };
  }

  // FR-16: the scores are adopted only when each judged route has exactly one.
  let scored = parity;
  if (parity) {
    const scores = adoptParityScores(parity.comparisons, raw.parity);
    if (!scores) {
      fail({
        passed: false,
        mode: 'full',
        source: 'Vision LLM aesthetic gate',
        critiqueSummary: 'Critic did not answer parity with exactly one entry per judged route, each naming the route, a whole-number structuralScore from 0 to 100, and differences and tokenConflicts as lists of non-empty strings.',
        actionableFixes: ['Re-run the critic.'],
        localConsistency: local,
        parity: unjudgedParity(parity, 'The critic\'s parity answer was refused.'),
      });
    }
    scored = {
      ...parity,
      status: 'checked',
      reason: `${judged.length} judged comparison(s) scored by the critic against the threshold ${parity.threshold}.`,
      scores,
    };
  }

  const summary = typeof raw.critiqueSummary === 'string' ? raw.critiqueSummary : '';
  const fixes = Array.isArray(raw.actionableFixes) ? raw.actionableFixes.map(String) : [];
  // `passed` is derived from the criteria by composeFeedback whenever a
  // request is present, so the critic's own boolean cannot overrule its
  // per-criterion answers.
  const out = composeFeedback({
    passed: raw.passed === true,
    mode: 'full',
    source: 'Vision LLM aesthetic gate',
    critiqueSummary: summary,
    actionableFixes: fixes,
    criteria,
    localConsistency: local,
    parity: scored,
  });
  if (!out.passed) {
    writeComposed(out);
    console.error(`❌ ${out.source}: ${out.critiqueSummary}`);
    out.actionableFixes.forEach((f) => console.error(`   → ${f}`));
    process.exit(1);
  }
  writeComposed(out);
  console.log('🎉 Visual review passed all gates. UI meets the committed design bar.');
  process.exit(0);
}

main().catch((e) => {
  console.error('Harness crashed:', e);
  process.exit(1);
});
