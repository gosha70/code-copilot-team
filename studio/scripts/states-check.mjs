// D8 states check (#293) — renders each FR-C/FR-D state to real markup
// and asserts on it. No new dependency: `tsc` and `react-dom/server`
// are already present, so the components are compiled to a temp dir and
// rendered there.
//
// WHY THIS EXISTS RATHER THAN A CHECKLIST. D6 established that the
// visual-review harness does not apply to the Studio. It does not
// follow that hand checking is the only option — hand checking cannot
// fail visibly and depends on diligence at one moment, which is the
// failure mode this arc keeps finding. This is the smallest thing that
// can fail on its own.
//
// THE MARKERS MUST BE MUTUALLY EXCLUSIVE, AND THAT IS ASSERTED.
// Asserting each state on its "distinguishing" copy is only as good as
// the copy being genuinely distinguishing: if graph-absent and
// graph-unbuilt shared a sentence, every per-state assertion would pass
// while the script conflated exactly the two states FR-C names. So the
// first check is that no marker appears in any other state's render.
//
// Usage: node studio/scripts/states-check.mjs   (from the repo root)

import { execFileSync } from "node:child_process";
import {
  mkdtempSync,
  readFileSync,
  readdirSync,
  rmSync,
  writeFileSync,
} from "node:fs";
import { dirname, join, relative, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const STUDIO = resolve(import.meta.dirname, "..");
// Compiled INSIDE the studio tree, not /tmp: node resolves bare imports
// ("react", "react-dom") by walking up to studio/node_modules, which a
// temp dir elsewhere on the filesystem cannot reach. Removed in the
// finally block, and the prefix is gitignored.
const out = mkdtempSync(join(STUDIO, ".states-tmp-"));

function fail(msg) {
  console.error(`FAIL: ${msg}`);
  process.exitCode = 1;
}

try {
  // Compile the two modules under test (JSX included) with the
  // already-installed tsc. React is aliased through the studio's own
  // node_modules by the module resolution below.
  // `--paths` is tsconfig-only, so extend the studio's own config
  // rather than restating its module resolution here — the compiled
  // output then matches what `next build` would produce.
  const cfg = join(out, "tsconfig.states.json");
  writeFileSync(
    cfg,
    JSON.stringify({
      extends: join(STUDIO, "tsconfig.json"),
      compilerOptions: {
        noEmit: false,
        jsx: "react-jsx",
        module: "esnext",
        target: "es2022",
        moduleResolution: "bundler",
        skipLibCheck: true,
        outDir: out,
        baseUrl: STUDIO,
        paths: { "@/*": ["./*"] },
      },
      include: [
        join(STUDIO, "components/SimilarPanel.tsx"),
        join(STUDIO, "lib/similarStates.ts"),
        join(STUDIO, "components/DevelopersPanel.tsx"),
        join(STUDIO, "components/DashboardCards.tsx"),
        join(STUDIO, "lib/paths.ts"),
        join(STUDIO, "lib/docLinks.ts"),
        join(STUDIO, "components/JudgeQuality.tsx"),
        join(STUDIO, "components/LoadSelection.tsx"),
        join(STUDIO, "components/JudgeProgress.tsx"),
        join(STUDIO, "components/MarkdownDoc.tsx"),
        join(STUDIO, "lib/urls.ts"),
        join(STUDIO, "components/ResponseTime.tsx"),
        join(STUDIO, "components/TraceTree.tsx"),
        join(STUDIO, "lib/traceView.ts"),
        join(STUDIO, "lib/searchView.ts"),
        join(STUDIO, "lib/llmsView.ts"),
        join(STUDIO, "lib/filterView.ts"),
        join(STUDIO, "components/SessionFilters.tsx"),
        join(STUDIO, "lib/feedbackView.ts"),
        join(STUDIO, "lib/lineageView.ts"),
        join(STUDIO, "components/LineagePanel.tsx"),
        join(STUDIO, "components/FeedbackControl.tsx"),
        join(STUDIO, "components/SessionHeader.tsx"),
        join(STUDIO, "lib/harnessView.ts"),
        join(STUDIO, "components/HarnessPanel.tsx"),
        join(STUDIO, "components/SessionTags.tsx"),
        join(STUDIO, "lib/graphView.ts"),
        join(STUDIO, "lib/askView.ts"),
        join(STUDIO, "lib/benchmarkIntro.ts"),
        join(STUDIO, "lib/teamView.ts"),
        join(STUDIO, "lib/runsView.ts"),
        join(STUDIO, "lib/reviewView.ts"),
        join(STUDIO, "components/RunReview.tsx"),
        join(STUDIO, "components/GraphCatalogue.tsx"),
        join(STUDIO, "components/GraphExplorer.tsx"),
        join(STUDIO, "global.d.ts"),
        join(STUDIO, "components/ui.tsx"),
      ],
    }),
  );
  execFileSync(join(STUDIO, "node_modules/.bin/tsc"), ["-p", cfg], {
    cwd: STUDIO,
    stdio: "inherit",
  });

  // tsc does NOT rewrite the "@/..." path alias in emitted JS — that is
  // a bundler's job, and there is no bundler here. Rewrite the aliases
  // to relative specifiers so plain node can load the output.
  const emitted = readdirSync(out, { recursive: true })
    .filter((f) => String(f).endsWith(".js"))
    .map((f) => join(out, String(f)));
  for (const file of emitted) {
    const src = readFileSync(file, "utf8").replace(
      /(from\s+")@\/([^"]+)(")/g,
      (_m, pre, spec, post) => {
        let rel = relative(dirname(file), join(out, spec)).replace(/\\/g, "/");
        if (!rel.startsWith(".")) rel = `./${rel}`;
        return `${pre}${rel}.js${post}`;
      },
    );
    // next/link is a bundler-era ESM entry that plain node cannot
    // resolve; for a static render a Link IS an anchor, so it is
    // stubbed as one (href and children survive, which is what the
    // assertions read).
    writeFileSync(
      file,
      src.replace(/from\s+"next\/link"/g, 'from "./__next_link_stub.js"'),
    );
  }
  writeFileSync(
    join(out, "components/__next_link_stub.js"),
    'import React from "react";\n' +
      "export default function Link({ href, children, ...rest }) {\n" +
      "  return React.createElement(\"a\", { href, ...rest }, children);\n}\n",
  );
  writeFileSync(join(out, "package.json"), '{"type":"module"}');

  const { renderToStaticMarkup } = await import("react-dom/server");
  const React = (await import("react")).default;

  const { default: SimilarPanel } = await import(
    pathToFileURL(join(out, "components/SimilarPanel.js"))
  );
  const { SIMILAR_COPY, SIMILAR_MARKERS, classifySimilar } = await import(
    pathToFileURL(join(out, "lib/similarStates.js"))
  );

  // ── T3: the similar-sessions panel ────────────────────────────────
  console.log("\nsimilar panel:");
  const similar = (neighbors) => ({
    session_id: 1,
    basis: "embedding",
    scores_are: "a snapshot of the last completed 'similar' pass",
    neighbors,
  });
  // Neighbour order is the producer's (best-first) and must render as
  // received: scores 0.91 then 0.72, identities z then a — so an
  // identity sort WOULD reorder, and a score sort would not. The
  // fixture discriminates a sort by either key.
  const NEIGHBOURS = [
    { session_key: "z", score: 0.91, id: null, project_path: null,
      started_at: null, basis: "embedding", kpi: null },
    { session_key: "a", score: 0.72, id: null, project_path: null,
      started_at: null, basis: "embedding", kpi: null },
  ];
  const SIMILAR_STATES = [
    ["neighbours present", "neighbours",
      classifySimilar({ ok: true, report: similar(NEIGHBOURS) }),
      SIMILAR_COPY.neighbours],
    ["no neighbours (healthy — the unclustered case)", "none",
      classifySimilar({ ok: true, report: similar([]) }), SIMILAR_COPY.none],
    ["absent from the graph (prerequisite, NOT 'no neighbours')",
      "prerequisite",
      classifySimilar({ ok: false, status: 503, message: "503",
        detail: { error: "session 1 has no graph node",
          prerequisite: "graph",
          guidance: "run graph to sync the graph, then similar" } }),
      SIMILAR_COPY.prerequisite],
    ["honest failure", "failed",
      classifySimilar({ ok: false, status: 500, message: "GET → 500" }),
      SIMILAR_COPY.failed],
  ];
  const simRendered = new Map();
  for (const [name, kind, state, marker] of SIMILAR_STATES) {
    const h = renderToStaticMarkup(React.createElement(SimilarPanel, { state }));
    simRendered.set(name, { kind, html: h });
    if (!h.includes(marker)) fail(`${name}: marker not rendered`);
    else console.log(`  ok  ${name}`);
  }
  for (const [name, kind, , marker] of SIMILAR_STATES) {
    if (!SIMILAR_MARKERS.includes(marker)) continue;
    for (const [otherName, other] of simRendered) {
      if (other.kind === kind) continue;
      if (other.html.includes(marker)) {
        fail(
          `${JSON.stringify(marker)} appears in state "${kind}" and in ` +
          `"${otherName}" — those two states are not distinguishable`,
        );
      }
    }
  }
  if (!process.exitCode) console.log("  ok  similar markers are unique");

  const simHtml = simRendered.get(SIMILAR_STATES[0][0]).html;
  const simOrder = [...simHtml.matchAll(/font-mono text-xs">([^<]+)</g)].map(
    (m) => m[1],
  );
  if (simOrder.join(",") !== "z,a") {
    fail(`FR-A: neighbours rendered as [${simOrder}] — expected [z,a]`);
  } else {
    console.log("  ok  FR-A: neighbours rendered as received");
  }
  // FR-E: the panel must state the snapshot basis AND refuse the
  // all-pairs reading.
  for (const [needle, what] of [
    ["snapshot of the last completed", "the snapshot note"],
    ["do not assert that these sessions are similar", "the not-pairwise note"],
  ]) {
    if (!simHtml.includes(needle)) fail(`FR-E: ${what} is not rendered`);
  }
  if (!process.exitCode) console.log("  ok  FR-E: basis + not-pairwise displayed");

  // FR-C: a prerequisite is only useful if its REMEDY reaches the user.
  // The producer tailors `guidance` per case (run embed / run graph /
  // run graph then similar); rendering the marker without it would show
  // a dead end.
  // The remedy is a BUTTON that runs the producing pipeline steps — not
  // a CLI command to copy (the owner's rule for every surface). Which
  // steps depends on which prerequisite is missing.
  const simMod = await import(pathToFileURL(join(out, "components/SimilarPanel.js")));
  const preState = SIMILAR_STATES[2][2];
  const renderSim = (props) => renderToStaticMarkup(React.createElement(simMod.default, props));
  const preHtml = renderSim({ state: preState, onCompute: () => {} });
  if (/\.\/scripts\/session-analytics/.test(preHtml)) fail("FR-C: the prerequisite state still tells the user to run a CLI command");
  else if (!/Build graph, embed and find similar/.test(preHtml)) fail("FR-C: missing graph → the button must run the graph build first");
  else if (!/Embed sessions and find similar/.test(renderSim({ state: { ...preState, detail: { ...preState.detail, prerequisite: "embedding" } }, onCompute: () => {} }))) fail("FR-C: missing embedding → embed + similar");
  else if (JSON.stringify(simMod.stepsFor("graph")) !== JSON.stringify(["graph", "embed", "similar"]) || JSON.stringify(simMod.stepsFor("embedding")) !== JSON.stringify(["embed", "similar"])) fail("stepsFor");
  else console.log("  ok  FR-C: a missing prerequisite is a button that runs the producing steps, never a CLI command");
  const readOnly = simRendered.get(SIMILAR_STATES[2][0]).html;
  if (/<button/.test(readOnly)) fail("read-only render (no onCompute) must not offer a button");
  else console.log("  ok  read-only render offers no button");
  const reason = simMod.neighbourReason({ shared: { tools: ["Bash", "Read"], common_tools: 2, error_types: ["timeout"], files: ["a.py"], same_project: true } });
  if (reason !== "same project · shares Bash, Read · same errors: timeout · touches a.py") fail(`reason: ${reason}`);
  else if (simMod.neighbourReason({ shared: { tools: [], common_tools: 0, error_types: [], files: [], same_project: false } }) !== "similar by transcript meaning only" || !/only the usual tools/.test(simMod.neighbourReason({ shared: { tools: [], common_tools: 3, error_types: [], files: [], same_project: false } }))) fail("empty reason");
  else console.log("  ok  the neighbour reason is said in checkable words");

  // ── developers panel (E1, #65) ──────────────────────────────────────
  // Both assertions below exist because review caught the panel failing
  // them: the cost denominator was carried in the payload but never
  // rendered, and a refresh failure left stale figures on screen with
  // nothing saying so. Type-checking passed in both cases — only
  // rendering the markup catches "the field exists but nobody shows it".
  const { default: DevelopersPanel } = await import(
    pathToFileURL(join(out, "components/DevelopersPanel.js"))
  );
  console.log("\ndevelopers panel:");

  // turns (100) is deliberately NOT priceable_turns (60): a developer
  // whose every eligible turn is priced must not read as partial just
  // because user turns exist. That distinction is the whole point of
  // the coverage assertions below.
  const devRow = (over = {}) => ({
    developer_id: "alice", display_name: null, sessions: 2, turns: 100,
    tool_calls: 5, errors: 1, projects: 2, first_seen: "2026-08-01T00:00:00Z",
    last_seen: "2026-09-01T00:00:00Z", cost_usd: 4.0, priced_turns: 25,
    priceable_turns: 60,
    ...over,
  });
  const devData = (rows, over = {}) => ({
    developers: rows, developer_count: rows.length,
    is_single_developer: rows.length <= 1, unattributed_sessions: 0,
    registered_without_sessions: [], ...over,
  });
  const renderDev = (data, stale) =>
    renderToStaticMarkup(React.createElement(DevelopersPanel, { data, stale }));

  // Unknown cost must never render as a figure someone could budget on.
  const unpriced = renderDev(devData([devRow({ cost_usd: null, priced_turns: 0 })]));
  if (unpriced.includes("$0.00")) {
    fail("unpriced developer renders $0.00 — unknown cost shown as free");
  } else if (!unpriced.includes("—")) {
    fail("unpriced developer renders neither a dash nor a cost");
  } else {
    console.log("  ok  unknown cost renders as a dash, not $0.00");
  }

  // The denominator behind a cost must REACH THE SCREEN, not just the
  // payload: 25 of 100 turns priced is a materially different claim
  // from a complete total, and this is the finding review raised.
  const partial = renderDev(devData([devRow()]));
  if (partial.includes("25 / 100")) {
    fail("coverage measured against every turn — user turns are never priceable");
  } else if (!partial.includes("25 / 60")) {
    fail("priced_turns is not rendered — cost total looks complete");
  } else {
    console.log("  ok  cost coverage is priced/ELIGIBLE turns, not /all turns");
  }

  // Fully-priced must not read as partial. This is the case the wrong
  // denominator got backwards: 60/60 eligible, with 40 unpriceable user
  // turns alongside, is complete coverage and must not be flagged amber.
  const complete = renderDev(devData([devRow({ priced_turns: 60 })]));
  if (complete.includes("text-amber-700")) {
    fail("fully-priced developer flagged as partial coverage");
  } else {
    console.log("  ok  fully-priced developer is not flagged partial");
  }

  // A failed refresh keeps the last good payload (useApi does not clear
  // it). Showing that as current is the silent-staleness finding.
  const stale = renderDev(devData([devRow()]), "GET /api/... → 500");
  if (!stale.includes("last successful load")) {
    fail("stale data rendered with no staleness warning");
  } else if (!stale.includes("25 / 60")) {
    fail("staleness warning replaced the data instead of annotating it");
  } else {
    console.log("  ok  stale refresh is annotated, not hidden or blanked");
  }

  // An EMPTY last-good payload plus a failed refresh. The harness only
  // covered stale non-empty data at first, and the empty branch
  // returned before the warning — so the emptiest possible screen was
  // the one asserting "nothing ingested" as current, unchallenged.
  const staleEmpty = renderDev(devData([]), "GET /api/... → 500");
  if (!staleEmpty.includes("last successful load")) {
    fail("empty stale payload presents 'no sessions' as current");
  } else if (!staleEmpty.includes("No sessions ingested")) {
    fail("staleness warning replaced the empty-state explanation");
  } else {
    console.log("  ok  empty + stale is annotated, not presented as current");
  }

  // The single-developer case is what every real store renders today.
  const single = renderDev(devData([devRow()]));
  if (!single.includes("single developer")) {
    fail("single-developer store renders one row with no explanation");
  } else {
    console.log("  ok  single-developer store explains itself");
  }

  // Ordering is the producer's, and deliberately not a leaderboard.
  const two = renderDev(
    devData([devRow({ developer_id: "alice" }),
             devRow({ developer_id: "zoe", sessions: 99, turns: 9999 })]),
  );
  const devOrder = [...two.matchAll(/font-mono text-xs">([^<]+)</g)].map((m) => m[1]);
  if (devOrder.join(",") !== "alice,zoe") {
    fail(`developers rendered as [${devOrder}] — expected [alice,zoe]`);
  } else {
    console.log("  ok  rows rendered as received (busiest not promoted)");
  }

  // ── #307 dashboard cards + helpers ────────────────────────────────
  const cards = await import(pathToFileURL(join(out, "components/DashboardCards.js")));
  const ui = await import(pathToFileURL(join(out, "components/ui.js")));
  const paths = await import(pathToFileURL(join(out, "lib/paths.js")));
  console.log("\ndashboard cards (#307):");
  const render = (C, props) => renderToStaticMarkup(React.createElement(C, props));

  // Latency: the measured-n is part of the number, never optional.
  const lat = render(cards.LatencyStat, {
    data: { measured_turns: 12, p50: 3, p90: 11.5, max: 54, sessions: 4, by_copilot: [], basis: "" },
    error: null,
  });
  if (!/12 assistant turns in 4 sessions/.test(lat)) {
    fail("latency stat renders a median without its measured-n");
  } else if (!/p90/.test(lat)) {
    fail("latency stat drops the p90");
  } else {
    console.log("  ok  median agent response carries measured-n and p90");
  }
  // #414: the basis sentence the API returns is printed, not swallowed.
  const latBasis = render(cards.LatencyStat, {
    data: { measured_turns: 12, p50: 3, p90: 11.5, max: 54, sessions: 4, by_copilot: [], basis: "seconds from the previous turn to each assistant turn" },
    error: null,
  });
  if (!/seconds from the previous turn to each assistant turn/.test(latBasis)) {
    fail("latency stat drops the basis sentence the API returned");
  } else {
    console.log("  ok  median agent response prints its basis");
  }
  const latEmpty = render(cards.LatencyStat, {
    data: { measured_turns: 0, p50: null, p90: null, max: null, sessions: 0, by_copilot: [], basis: "" },
    error: null,
  });
  if (/\b0s\b|NaN/.test(latEmpty) || !/no turn carries timestamps/.test(latEmpty)) {
    fail("latency stat with nothing measured does not say so");
  } else {
    console.log("  ok  unmeasured latency is stated, not shown as 0s");
  }

  // Label distribution: every bar is a link to its traces page.
  const labels = render(cards.LabelDistributionCard, {
    data: { labels: [
      { label: "rework_detected", true: 7, total: 40 },
      { label: "user_corrects_agent", true: 3, total: 40 },
      { label: "never_fired", true: 0, total: 0 },
    ] },
  });
  const links = [...labels.matchAll(/href="\/labels\/([^"]+)"/g)].map((m) => m[1]);
  if (links.join(",") !== "rework_detected,user_corrects_agent") {
    fail(`label distribution links were [${links}] — expected one per label with data`);
  } else {
    console.log("  ok  each label with data links to its traces page");
  }
  const noLabels = render(cards.LabelDistributionCard, { data: { labels: [] } });
  if (!/No heuristic labels yet/.test(noLabels)) fail("empty label distribution has no explanation");
  else console.log("  ok  empty label distribution explains itself");

  // Recent errors: an empty list says so; a full one is capped at 15.
  const errs = render(cards.RecentErrorsCard, {
    errors: Array.from({ length: 30 }, (_, i) => ({
      error_type: "ToolError", tool_name: `t${i}`, message: "m", copilot: "claude-code", project_path: "/a/b/c",
    })),
  });
  if ((errs.match(/<tr class/g) || []).length !== 15) fail("recent errors not capped at 15 rows");
  else console.log("  ok  recent errors capped at 15 rows");
  if (!/No tool errors recorded/.test(render(cards.RecentErrorsCard, { errors: [] }))) {
    fail("empty recent errors has no explanation");
  } else {
    console.log("  ok  empty recent errors explains itself");
  }

  // Cost by outcome: zero rows are not drawn, and money is formatted as money.
  const cost = render(cards.CostByOutcomeCard, {
    data: { by_phase: [{ phase: "build", cost_usd: 12.5, sessions: 3 }, { phase: "plan", cost_usd: 0, sessions: 2 }],
            by_sentiment: [] },
  });
  if (!/\$12\.50/.test(cost)) fail("cost by outcome does not format money");
  else if (/plan \(2\)/.test(cost)) fail("cost by outcome draws a zero-cost phase");
  else console.log("  ok  cost by outcome formats money and skips zero rows");

  // Phase process renders nothing when no project has history.
  const noPhases = render(cards.PhaseProcessCard, {
    data: { projects: [{ project_path: "/p", has_workflow_history: false, features: [], history_may_be_truncated: false }],
            projects_with_history: 0, retention_cap: 50, any_history_may_be_truncated: false, absence_note: "n", source_root_configured: true },
  });
  if (noPhases !== "") fail("phase-process card renders with no history");
  else console.log("  ok  phase-process card is absent without history");

  // A failed refresh is annotated, never presented as current; a failed
  // first load leaves a card that says so, not a blank.
  const staleLabels = render(cards.LabelDistributionCard, {
    data: { labels: [{ label: "rework_detected", true: 1, total: 2 }] },
    stale: "GET /api/dashboard/labels failed on the server.",
  });
  if (!/last successful load/.test(staleLabels)) fail("stale label card not annotated");
  else console.log("  ok  stale card is annotated, not presented as current");
  const failed = render(cards.FailedCard, { title: "Cost by outcome", error: "The API is not reachable." });
  if (!/could not be loaded/.test(failed) || !/API is not reachable/.test(failed)) fail("failed card lacks its reason");
  else console.log("  ok  failed first load leaves a card that says why");
  const staleLat = render(cards.LatencyStat, {
    data: { measured_turns: 12, p50: 3, p90: 11.5, max: 54, sessions: 4, by_copilot: [], basis: "" },
    error: "refresh failed",
  });
  if (!/last successful load/.test(staleLat)) fail("stale latency stat not annotated");
  else console.log("  ok  stale latency stat is annotated");

  // Empty + stale: an empty result from the last successful load still
  // carries the refresh-failed annotation (it was the reviewer's repro).
  const emptyStale = [
    ["cost", render(cards.CostByOutcomeCard, { data: { by_phase: [], by_sentiment: [] }, stale: "boom" })],
    ["labels", render(cards.LabelDistributionCard, { data: { labels: [] }, stale: "boom" })],
    ["errors", render(cards.RecentErrorsCard, { errors: [], stale: "boom" })],
    ["latency", render(cards.LatencyStat, {
      data: { measured_turns: 0, p50: null, p90: null, max: null, sessions: 0, by_copilot: [], basis: "" },
      error: "boom",
    })],
  ];
  for (const [name, html] of emptyStale) {
    if (!/last successful load/.test(html)) fail(`empty ${name} card hides a failed refresh`);
    else console.log(`  ok  empty ${name} card still annotates a failed refresh`);
  }

  // Empty store: zeros are a doorway, and the card says where it leads —
  // differently for "nothing loaded", "everything excluded as noise", and
  // "the store did not answer".
  const emptyNone = render(cards.EmptyStore, { excludedNoise: 0, sources: "Reading from — claude-code: ~/.claude/projects", storeReachable: true });
  if (!/No sessions have been loaded/.test(emptyNone) || !/href="\/analysis"/.test(emptyNone)) fail("empty store (nothing loaded) does not point at Analysis → Load sessions");
  else if (!/reads claude-code/.test(emptyNone)) fail("empty store does not say what Load sessions would read");
  else console.log("  ok  empty store → Analysis → Load sessions, with the source folders");
  const emptyNoise = render(cards.EmptyStore, { excludedNoise: 1, sources: null, storeReachable: true });
  if (!/excluded as noise/.test(emptyNoise) || !/href="\/sessions"/.test(emptyNoise) || !/Show excluded/.test(emptyNoise)) fail("all-noise store does not explain the exclusion or point at the toggle");
  else console.log("  ok  all-noise store explains the exclusion and points at Show excluded");
  const emptyDown = render(cards.EmptyStore, { excludedNoise: 0, sources: null, storeReachable: false });
  if (!/not reachable/.test(emptyDown) || /No sessions have been loaded/.test(emptyDown)) fail("unreachable store presented as an empty one");
  else console.log("  ok  unreachable store is not presented as empty");

  // Helpers (F10, F12, F15).
  const de = ui.describeError;
  if (de(new TypeError("Failed to fetch")) !== "The API is not reachable.") fail("describeError leaks 'Failed to fetch'");
  else if (de(new Error("GET /api/graph/node-counts → 503")) !== "GET /api/graph/node-counts not available yet.") fail(`describeError status mapping: ${de(new Error("GET /api/graph/node-counts → 503"))}`);
  else console.log("  ok  describeError speaks in words, keeps the path");
  const el = ui.elideMiddle("mcp__claude-in-chrome__navigate", 26);
  if (!el.startsWith("mcp__claude") || !el.endsWith("navigate") || !el.includes("…")) fail(`elideMiddle lost an end: ${el}`);
  else if (ui.elideMiddle("bash", 26) !== "bash") fail("elideMiddle touches a short label");
  else console.log("  ok  elideMiddle keeps head and tail");
  if (paths.pathFromValue("sqlite:////Users/x/a.db") !== "/Users/x/a.db") fail("pathFromValue does not strip the sqlite scheme");
  else if (paths.pathFromValue("/plain/dir") !== "/plain/dir") fail("pathFromValue changes a plain path");
  else console.log("  ok  picker start path strips the DSN scheme");

  // ── #309 Learn center: link + image resolution over the real link forms
  const dl = await import(pathToFileURL(join(out, "lib/docLinks.js")));
  console.log("\nlearn links (#309):");
  const slugs = {
    "README.md": "README",
    "adapters/claude-code/docs/hooks-guide.md": "adapters--claude-code--docs--hooks-guide",
    "adapters/claude-code/docs/agent-traces.md": "adapters--claude-code--docs--agent-traces",
    "shared/capabilities/COMPATIBILITY.md": "shared--capabilities--COMPATIBILITY",
  };
  const repo = "https://github.com/x/y";
  const cases = [
    // [href, from, expected kind, expected href]
    ["adapters/claude-code/docs/hooks-guide.md", "README.md", "learn", "/learn/adapters--claude-code--docs--hooks-guide"],
    ["agent-traces.md", "adapters/claude-code/docs/hooks-guide.md", "learn", "/learn/adapters--claude-code--docs--agent-traces"],
    ["../README.md#quick-start", "docs/developer-cookbook.md", "learn", "/learn/README#quick-start"],
    ["../../../shared/capabilities/COMPATIBILITY.md", "adapters/pi/docs/quickstart.md", "learn", "/learn/shared--capabilities--COMPATIBILITY"],
    ["specs/pi-harness-adoption/lessons-learned.md", "README.md", "external", `${repo}/blob/master/specs/pi-harness-adoption/lessons-learned.md`],
    ["#documentation", "README.md", "anchor", "#documentation"],
    ["https://example.com/x", "README.md", "external", "https://example.com/x"],
  ];
  for (const [href, from, kind, expected] of cases) {
    const r = dl.resolveDocLink(href, from, slugs, repo, "master");
    if (r.kind !== kind || r.href !== expected) {
      fail(`resolveDocLink(${href} from ${from}) → ${r.kind} ${r.href}, expected ${kind} ${expected}`);
    } else {
      console.log(`  ok  ${href} from ${from} → ${kind}`);
    }
  }
  const imgCases = [
    ["images/mapatlas-claude-demo.jpg", "docs/mapatlas-harness-experiment.md", "http://api/api/docs/image/mapatlas-claude-demo.jpg"],
    ["docs/images/configuration-layers.png", "README.md", "http://api/api/docs/image/configuration-layers.png"],
    ["/docs/images/CCT_LOGO.png", "README.md", "http://api/api/docs/image/CCT_LOGO.png"],
    ["shots/x.png", "adapters/pi/docs/quickstart.md", `${repo}/raw/master/adapters/pi/docs/shots/x.png`],
    ["https://cdn.example/x.png", "README.md", "https://cdn.example/x.png"],
  ];
  for (const [src, from, expected] of imgCases) {
    const got = dl.resolveDocImage(src, from, "http://api", "/api/docs/image/", "docs/images", repo, "master");
    if (got !== expected) fail(`resolveDocImage(${src} from ${from}) → ${got}, expected ${expected}`);
    else console.log(`  ok  image ${src} from ${from}`);
  }
  const toc = dl.tableOfContents("# Title\n```sh\n# not a heading\n```\n## Quick Start\n## Quick Start\n### `code` head");
  const ids = toc.map((h) => h.id).join(",");
  const lines = toc.map((h) => h.line).join(",");
  if (ids !== "title,quick-start,quick-start-1,code-head") fail(`toc ids were ${ids}`);
  else if (lines !== "1,5,6,7") fail(`toc lines were ${lines}`);
  else console.log("  ok  toc skips fenced code, dedupes repeats, and carries source lines");

  // ── #313 judge quality card ────────────────────────────────────────
  const { default: JudgeQuality } = await import(pathToFileURL(join(out, "components/JudgeQuality.js")));
  console.log("\njudge quality (#313):");
  const jq = (props) => renderToStaticMarkup(React.createElement(JudgeQuality, { onSelect: () => {}, error: null, ...props }));
  const runs2 = {
    rubrics: [
      { source: "rubric:heuristic-v1", name: "heuristic-v1", turns: 50, first: null, last: null, judge: "ollama:llama3.2" },
      { source: "rubric:rerun", name: "rerun", turns: 50, first: null, last: null, judge: "ollama:llama3.2" },
    ],
    humans: [], min_pairs: 20,
  };
  const one = jq({ runs: { ...runs2, rubrics: runs2.rubrics.slice(0, 1) }, report: null, a: "", b: "" });
  if (!/One label source so far/.test(one) || !/labels sample/.test(one)) fail("single-source card lacks the how-to");
  else console.log("  ok  one source → says what to do next");
  const rep = {
    a: "rubric:heuristic-v1", b: "rubric:rerun", turns_a: 50, turns_b: 50, turns_shared: 50, min_pairs: 20,
    labels: [
      { label: "user_gives_command", n: 50, agreement: 0.9, kappa: 0.71, a_true: 20, b_true: 22, sufficient: true },
      { label: "user_asks_question", n: 6, agreement: 1.0, kappa: null, a_true: 0, b_true: 0, sufficient: false },
    ],
    sentiment: { n: 50, exact: 0.8, sufficient: true },
    interaction_quality: { n: 50, within_1: 0.95, exact: 0.5, sufficient: true },
    completion_claims: {
      claims: 57, decided: 52, contradicted: 7, min_pairs: 20, rate: 7 / 52, reasons: [],
      line: "estimate, interactive sessions: judge run heuristic-v1-claims marks 7 of 52 answered completion claims as contradicted (13.5%); agreement with human:you: claim kappa 0.71 over 48 turns, contradiction kappa 0.64 over 31 turns",
    },
    basis: "b",
  };
  const full = jq({ runs: runs2, report: rep, a: rep.a, b: rep.b });
  if (!/50 turns labelled by both/.test(full)) fail("agreement card lacks the shared-n line");
  else if (!/not evidence/.test(full)) fail("agreement card lacks the pair-floor note");
  else if (!/text-slate-500[^>]*title="only 6 pairs/.test(full)) fail("insufficient row not greyed with its n");
  else if (!/90%/.test(full) || !/0\.71/.test(full)) fail("agreement/kappa not rendered");
  else console.log("  ok  agreement table: n, %, κ, greyed under-floor rows");
  const none = jq({ runs: runs2, report: { ...rep, turns_shared: 0, labels: [] }, a: rep.a, b: rep.b });
  if (!/share no turns/.test(none)) fail("zero shared turns not explained");
  else console.log("  ok  zero shared turns is explained, not a blank table");

  // The completion-claim line (#649): printed as it comes, and no
  // percentage beyond the table's own when the report withholds the rate.
  const percents = (html) => (html.replace(/<[^>]*>/g, " ").match(/[\d.]+\s*%/g) || []).join(" ");
  const tablePercents = "90% 100% 80% 95%";
  if (!full.includes(rep.completion_claims.line)) fail("the estimate line is not printed as the report gives it");
  else if (percents(full) !== `${tablePercents} 13.5%`) fail(`an estimate adds only the line's own percentage; got ${percents(full)}`);
  else console.log("  ok  completion claims: the estimate line is printed as it comes");
  const reasons = [
    "12 answered completion claims in judge run heuristic-v1-claims, 20 needed",
    "6 turns labelled by both for completion_claim_contradicted, 20 needed",
  ];
  const withheld = {
    claims: 12, decided: 12, contradicted: 3, min_pairs: 20, rate: null, reasons,
    line: `no estimate: not enough data (${reasons.join("; ")})`,
  };
  const noRate = jq({ runs: runs2, report: { ...rep, completion_claims: withheld }, a: rep.a, b: rep.b });
  if (!noRate.includes(withheld.line)) fail("a withheld estimate does not say why");
  else if (percents(noRate) !== tablePercents) fail(`a percentage is printed for a withheld rate; got ${percents(noRate)}`);
  else console.log("  ok  completion claims: a withheld rate prints its reasons and no percentage");
  const claimsOnly = jq({
    runs: runs2,
    report: {
      ...rep, turns_shared: 0,
      labels: [{ label: "follows_completion_claim", n: 22, agreement: 0.9, kappa: 0.8, a_true: 9, b_true: 9, sufficient: true }],
      completion_claims: withheld,
    },
    a: rep.a, b: rep.b,
  });
  if (/share no turns/.test(claimsOnly) || !claimsOnly.includes(withheld.line)) fail("turns with only the completion-claim labels are reported as no shared turns");
  else console.log("  ok  completion claims: a person's claim labels alone still show the table and the line");

  // ── which sessions to load (owner's selection requirement) ──────────
  console.log("\nload selection:");
  const ls = await import(pathToFileURL(join(out, "components/LoadSelection.js")));
  const MB = 1024 * 1024;
  const disc = {
    sessions: [
      { copilot: "claude-code", session_id: "a", source: "-Users-x-proj", files: 1, bytes: 3 * MB, modified: "2026-09-07T10:00:00+00:00", modified_epoch: 3, loaded: false },
      { copilot: "claude-code", session_id: "b", source: "-Users-x-other", files: 2, bytes: 250 * MB, modified: "2026-09-06T10:00:00+00:00", modified_epoch: 2, loaded: true, store_id: 88 },
    ],
    total: 2, total_bytes: 253 * MB, new: 1, new_bytes: 3 * MB, cap: 500,
  };
  const noPick = ls.loadPlan(disc, new Set(), "", "");
  if (noPick.label !== "Load 1 new session" || noPick.bytes !== 3 * MB || noPick.body.session_ids) fail(`no pick → every new session under the filters; got ${JSON.stringify(noPick)}`);
  else console.log("  ok  no pick loads the new sessions under the filters");
  const filtered = ls.loadPlan(disc, new Set(), "2026-09-01", "5");
  if (filtered.body.since !== "2026-09-01" || filtered.body.limit !== 5) fail("filters do not reach the load body");
  else console.log("  ok  since/limit reach the load body");
  const pick = ls.loadPlan(disc, new Set(["b"]), "2026-09-01", "5");
  if (pick.label !== "Load 1 selected" || pick.bytes !== 250 * MB || !pick.body.session_ids || pick.body.since) fail(`a pick must win over the filters; got ${JSON.stringify(pick)}`);
  else console.log("  ok  an explicit pick wins over the filters");
  const nothing = ls.loadPlan({ ...disc, new: 0, new_bytes: 0 }, new Set(), "", "");
  if (nothing.count !== 0) fail("all-loaded listing still offers a load");
  else console.log("  ok  all loaded → nothing to load");
  const bySize = ls.sortSessions(disc.sessions, "bytes", "desc");
  if (bySize.map((s) => s.session_id).join(",") !== "b,a") fail(`size sort wrong: ${bySize.map((s) => s.session_id)}`);
  else if (ls.sortSessions(disc.sessions, "source", "asc").map((s) => s.session_id).join(",") !== "b,a") fail("source sort wrong");
  else if (ls.sortSessions(disc.sessions, "state", "asc").map((s) => s.session_id).join(",") !== "a,b") fail("state sort wrong");
  else if (ls.sortSessions(disc.sessions, "modified", "desc").map((s) => s.session_id).join(",") !== "a,b") fail("modified sort wrong");
  else console.log("  ok  load rows sort by size, source, state and modified");
  const panelProps = {
    listing: disc, error: null, since: "", limit: "", picked: new Set(["b"]), running: false,
    onSince() {}, onLimit() {}, onTogglePick() {}, onPickNew() {}, onClearPicks() {}, onLoad() {},
  };
  const panel = render(ls.default, panelProps);
  if (!/Load 1 selected/.test(panel) || !/250\.0 MB to read/.test(panel)) fail("panel button does not say what it loads and how much");
  else if (!/large load/.test(panel)) fail("a 250 MB load carries no size warning");
  else if (!/>new</.test(panel) || !/>loaded</.test(panel)) fail("rows lack the new/loaded state");
  else if (!/2 found · 1 new/.test(panel)) fail("listing summary missing");
  else console.log("  ok  panel: labelled button, size + large-load warning, new/loaded rows");
  // A loaded row must lead somewhere: its session id links to the session
  // page (the store id the listing now carries). A new row has no page
  // yet, so exactly one of the two fixture rows carries a link.
  const sessionPageLinks = (panel.match(/href="\/sessions\/\d+"/g) || []).length;
  if (sessionPageLinks !== 1) fail(`loaded rows must link to their session page (got ${sessionPageLinks} links)`);
  else console.log("  ok  a loaded row links to its session page; a new row does not");
  const small = render(ls.default, { ...panelProps, picked: new Set() });
  if (/large load/.test(small) || !/3\.0 MB to read/.test(small)) fail("small load wrongly warned, or size missing");
  else console.log("  ok  a small load is not warned");
  const capped = render(ls.default, { ...panelProps, listing: { ...disc, total: 900 } });
  if (!/newest 2 of 900/.test(capped)) fail("capped listing does not say so");
  else console.log("  ok  capped listing says how many are not shown");
  const empty = render(ls.default, { ...panelProps, listing: { ...disc, sessions: [], total: 0, new: 0, new_bytes: 0, total_bytes: 0 }, picked: new Set() });
  if (!/No sessions under the source roots match/.test(empty)) fail("empty listing is a blank table");
  else console.log("  ok  empty listing explains itself");
  const down = render(ls.default, { ...panelProps, listing: null, error: "could not list sessions: boom" });
  if (!/could not list sessions/.test(down) || /Listing sessions…/.test(down)) fail("listing error hidden behind a spinner");
  else console.log("  ok  listing failure is shown");

  // ── judge progress + the judge choice ──────────────────────────────
  console.log("\njudge progress:");
  const jp = await import(pathToFileURL(join(out, "components/JudgeProgress.js")));
  const half = { total: 50, labeled: 25, parse_ok: 24, parse_failed: 1, last_error: "HTTP 404: model 'x' not found", judge: "ollama:x" };
  const sum = jp.progressSummary(half, 50);
  if (sum.pct !== 50 || !/25 of 50 turns/.test(sum.line) || !/24 labelled/.test(sum.line) || !/1 failed/.test(sum.line)) fail(`progress line wrong: ${JSON.stringify(sum)}`);
  else if (!/30\.0 turns\/min/.test(sum.line) || !/about 50s left/.test(sum.eta)) fail(`rate/eta wrong: ${JSON.stringify(sum)}`);
  else console.log("  ok  progress line: done/total, labelled, failed, rate, time left");
  const slow = jp.progressSummary({ ...half, labeled: 10, parse_ok: 10, parse_failed: 0, last_error: "" }, 300);
  if (!/about 20 min left/.test(slow.eta)) fail(`long eta not in minutes: ${slow.eta}`);
  else console.log("  ok  a long remaining time is in minutes");
  const bar = render(jp.default, { progress: half, seconds: 50, running: true });
  if (!/width:50%/.test(bar) || !/Last failure: HTTP 404/.test(bar)) fail("bar or last-failure line missing");
  else console.log("  ok  bar at 50% and the last failure named");
  const dead = render(jp.default, { progress: { ...half, labeled: 5, parse_ok: 0, parse_failed: 5 }, seconds: 5, running: true });
  if (!/Every call is failing/.test(dead) || !/Settings/.test(dead)) fail("all-failing run not called out");
  else console.log("  ok  every-call-failing is called out with a next step");
  const fin = render(jp.default, { progress: { ...half, labeled: 50, parse_ok: 49 }, seconds: 100, running: false });
  if (/left/.test(fin) || !/width:100%/.test(fin)) fail("finished run still shows time left");
  else console.log("  ok  finished run: full bar, no time left");
  const conf = { spec: "ollama:qwen3.6:27b", backend: "ollama", model: "qwen3.6:27b", source: "settings", by_copilot: {} };
  if (jp.judgeChoiceLabel(conf) !== "ollama:qwen3.6:27b (Settings)") fail(`judge choice label: ${jp.judgeChoiceLabel(conf)}`);
  else if (!/packaged default/.test(jp.judgeChoiceLabel({ ...conf, source: "packaged default" }))) fail("packaged default not named");
  else if (!/Settings/.test(jp.judgeChoiceLabel(undefined))) fail("no-config label does not point at Settings");
  else console.log("  ok  the default judge choice names what Settings says and where it is set");

  // ── Learn: fenced code blocks ────────────────────────────────────────
  console.log("\nlearn code blocks:");
  try {
    const md = await import(pathToFileURL(join(out, "components/MarkdownDoc.js")));
    const index = { sections: [], finding_links: {} };
    const docOf = (body) => ({
      slug: "x", path: "docs/x.md", section: "start", kind: "doc", title: "X", description: "",
      page_type: "doc", generated: false, frontmatter: {}, body,
    });
    const page = render(md.default, {
      doc: docOf("Prose with `inline` code.\n\n```\nplain fence\nline two\n```\n\n```bash\necho tagged\n```\n"),
      index,
    });
    const pres = page.match(/<pre[^>]*>[\s\S]*?<\/pre>/g) || [];
    if (pres.length !== 2) fail(`expected 2 code blocks, got ${pres.length}`);
    else if (pres.some((p) => /bg-slate-100/.test(p))) fail("a fenced block carries the inline-code light background (white bars)");
    else if (!/plain fence/.test(pres[0]) || !/echo tagged/.test(pres[1])) fail("fenced block text missing");
    else if (!/<code class="bg-slate-100[^"]*">inline<\/code>/.test(page)) fail("inline code lost its style");
    else console.log("  ok  fences with and without a language render as dark blocks; inline code keeps its style");
    const logo = render(md.default, { doc: docOf('![Logo](/docs/images/x.png "width=250")\n\n# Title\n'), index: { ...index, image_route: "/api/docs/image", repo_url: "", repo_branch: "master" } });
    if (!/<img[^>]*width="250"/.test(logo) || /title="width=250"/.test(logo)) fail("README logo width not applied (or leaked as a tooltip)");
    else if (md.imageWidth("hello") !== undefined) fail("a real title mistaken for a width");
    else console.log("  ok  an HTML <img width> from a README keeps its width");
    const png1x1 = "data:image/png;base64,iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAYAAAAfFcSJAAAADUlEQVR42mNkYPhfDwAChwGA60e6kgAAAABJRU5ErkJggg==";
    const embedded = render(md.default, { doc: docOf(`![][shot]\n\n[shot]: <${png1x1}>\n`), index: { ...index, image_route: "/api/docs/image", repo_url: "", repo_branch: "master" } });
    if (!/<img[^>]*src="data:image\/png;base64,/.test(embedded)) fail("embedded data:image screenshot dropped (empty src)");
    else if (md.docUrlTransform("javascript:alert(1)") !== "") fail("unsafe URL scheme let through");
    else console.log("  ok  embedded data:image screenshots render; unsafe schemes still dropped");
    const noSrc = render(md.default, { doc: docOf("![missing]()\n"), index: { ...index, image_route: "/api/docs/image", repo_url: "", repo_branch: "master" } });
    if (/<img/.test(noSrc)) fail("an image with no source still rendered an <img>");
    else console.log("  ok  an image with no source renders no <img>");
  } catch (e) {
    fail(`MarkdownDoc could not be rendered: ${e && e.message ? e.message : e}`);
  }

  // ── which judge URLs count as local ───────────────────────────────
  console.log("\nlocal judge urls:");
  const { isPrivateUrl } = await import(pathToFileURL(join(out, "lib/urls.js")));
  const local = [
    "http://localhost:1234/v1",
    "http://127.0.0.1:8001",
    "http://192.168.1.23:8001/v1",
    "http://spark-c2e5.local:8001",
    "http://10.0.0.5:8000",
    "http://172.20.1.1:8000",
    "http://spark:8001/v1",
    "http://gpu-1.lan:8000",
    "http://169.254.10.20:8001", // IPv4 link-local
    "http://100.101.102.103:8001/v1", // CGNAT / Tailscale
    "http://[fd12:3456::1]:8001", // IPv6 unique-local
    "http://[fe80::1]:8001", // IPv6 link-local
    "http://[::1]:8001", // IPv6 loopback, bracket form
  ];
  const remote = [
    "https://api.openai.com/v1",
    "http://172.32.0.1:8000", // just outside 172.16/12
    "http://100.128.0.1:8001", // just outside 100.64/10
    "http://[2001:db8::1]:8000", // public IPv6
    "http://spark.tail1234.ts.net:8001", // Funnel shares the suffix: warns
    "http://8.8.8.8",
    "not a url",
  ];
  const wrongLocal = local.filter((u) => !isPrivateUrl(u));
  const wrongRemote = remote.filter((u) => isPrivateUrl(u));
  if (wrongLocal.length || wrongRemote.length) fail(`isPrivateUrl wrong for ${JSON.stringify([...wrongLocal, ...wrongRemote])}`);
  else console.log("  ok  LAN/.local/.lan/bare names are local; hosted and public addresses are not");

  // ── response time card ─────────────────────────────────────────────
  console.log("\nresponse time:");
  const rt = await import(pathToFileURL(join(out, "components/ResponseTime.js")));
  const turn = (seq, role, lat, text = "") => ({ sequence_num: seq, role, latency_seconds: lat, content_preview: text, content: null, archived: false, timestamp: null, has_tool_use: false, slash_command: null, sentiment: null });
  const turns = [turn(1, "user", null, "q"), turn(2, "assistant", 0.5), turn(3, "assistant", 2), turn(4, "assistant", 45, "running the test suite"), turn(5, "assistant", 964, "reading the whole tree"), turn(6, "user", 3)];
  const h = rt.latencyBuckets(turns);
  if (h.measured !== 4 || h.slow !== 2) fail(`measured/slow wrong: ${JSON.stringify(h)}`);
  else if (h.buckets.map((b) => b.count).join(",") !== "1,1,0,0,1,0,1") fail(`bands wrong: ${h.buckets.map((b) => b.count)}`);
  else console.log("  ok  histogram counts assistant turns only, into the right bands");
  if (!/2 of 4 assistant turns \(50%\) took 30 s or longer/.test(rt.latencyVerdict(4, 2))) fail("verdict text");
  else if (!/under 30 s/.test(rt.latencyVerdict(4, 0)) || !/nothing is measured/.test(rt.latencyVerdict(0, 0))) fail("verdict edge cases");
  else console.log("  ok  the verdict names the share over 30 s, or says all fast / nothing measured");
  const card = render(rt.default, { latency: { measured_turns: 4, p50: 2, p90: 45, max: 964, slowest: [{ sequence_num: 5, seconds: 964 }, { sequence_num: 4, seconds: 45 }] }, turns });
  if (!/Median response/.test(card) || !/16m 4s/.test(card) || !/50%/.test(card)) fail("KPI tiles missing");
  else if (!/href="#turn-5"/.test(card) || !/reading the whole tree/.test(card)) fail("slowest table lacks the link or the turn text");
  else if (!/bg-rose-500/.test(card) || !/width:100%/.test(card)) fail("histogram bars missing");
  else console.log("  ok  card: tiles, bars, slowest-turn table with links and text");

  // ── session header ─────────────────────────────────────────────────
  console.log("\nsession header:");
  const sh = await import(pathToFileURL(join(out, "components/SessionHeader.js")));
  const es = (median, p90) => ({ observations: 14, sufficient: true, median, p90, max: p90 * 2 });
  const v = sh.versusProject(4659, es(2114, 6457));
  if (!/2\.2× the project median/.test(v.note) || v.tone !== "default") fail(`versus: ${JSON.stringify(v)}`);
  else if (sh.versusProject(7000, es(2114, 6457)).tone !== "warn" || !/above its p90/.test(sh.versusProject(7000, es(2114, 6457)).note)) fail("past-p90 not flagged");
  else if (sh.versusProject(2100, es(2114, 6457)).note !== "about the project median") fail("near-median wording");
  else if (sh.versusProject(5, { observations: 3, sufficient: false, median: 4, p90: 9, max: 9 }).note !== "") fail("insufficient baseline must say nothing");
  else if (sh.projectName("/Users/x/dev/repo/code-copilot-team/") !== "code-copilot-team" || sh.projectName(null) !== "(no project path)") fail("project name");
  else console.log("  ok  comparison wording: ×median, near-median, above p90, withheld when insufficient");
  const a4none = { cli_version: null, cct_version: null, cct_sha: null, instructions_digest: null, providers_digest: null, harness_mixed: null };
  const detail = { id: 1, tags: { favorite: false, todo: false, analyzed_kinds: 0, analysis_kinds_total: 3 }, cost_coverage: { priced_turns: 0, priceable_turns: 10, complete: false }, copilot: "claude-code", session_id: "abc", project_path: "/Users/x/dev/repo/code-copilot-team", model: "claude-opus-5", turn_count: 4659, tool_call_count: 1543, error_count: 46, started_at: "2026-09-03T11:46:54Z", duration_seconds: 284400, cost_usd: null, turns: [], tool_usage: [], errors: [], latency: null, feedback: [], ...a4none };
  const base = { scope: "project", sessions: 14, turns: es(2114, 6457), tool_calls: es(600, 2000), errors: es(10, 40), duration_seconds: es(100000, 250000), cost_usd: { observations: 0, sufficient: false, median: null, p90: null, max: null }, cost_usd_coverage: { sessions_with_any_priced_turn: 0, sessions_fully_priced: 0, sessions_with_priceable_turns: 0 }, min_observations: 5, basis: "" };
  const head = render(sh.default, { data: detail, baseline: base });
  if (!/<h1[^>]*>code-copilot-team<\/h1>/.test(head)) fail("title is not the project name");
  else if (!/claude-opus-5/.test(head) || !/claude-code/.test(head)) fail("copilot/model badges missing");
  else if (!/2\.2× the project median/.test(head) || !/1\.0 per 100 turns/.test(head) || !/above its p90/.test(head)) fail("tile notes missing");
  else if (!/14 other sessions of this project/.test(head) || !/no priced turns/.test(head)) fail("baseline fact or cost note missing");
  else if (!/<dt[^>]*>Started<\/dt>/.test(head) || !/<dt[^>]*>Session id<\/dt>/.test(head) || !/>abc</.test(head)) fail("labelled facts (Started, Session id) missing");
  else if (!/wall clock, first entry to last/.test(head)) fail("the Duration tile does not state what it measures (#414)");
  else console.log("  ok  header: project title, badges, five tiles with comparisons, duration defined");
  // The Overview's "Avg duration" tile and the Benchmark column live on
  // pages that fetch, which this check does not render; their notes are
  // checked at the source: the Overview builds its note from
  // DURATION_BASIS and the Benchmark header carries the definition
  // (review of PR #423).
  const overviewSrc = readFileSync(join(STUDIO, "app/page.tsx"), "utf8");
  const benchSrc = readFileSync(join(STUDIO, "app/benchmark/page.tsx"), "utf8");
  if (!/label="Avg duration"[\s\S]{0,300}\$\{DURATION_BASIS\}/.test(overviewSrc)) fail("source: the Overview's Avg duration note is not built from DURATION_BASIS (#414)");
  else if (!/title="wall clock, first entry to last[^"]*"[\s\S]{0,120}Avg session duration/.test(benchSrc)) fail("source: the Benchmark duration column does not state what it measures (#414)");
  else console.log("  ok  source: the Overview and Benchmark duration notes carry the definition");
  const bare = render(sh.default, { data: { ...detail, project_path: null, model: null, started_at: null, duration_seconds: null }, baseline: null });
  if (!/no project path/.test(bare) || !/too few sessions of this project/.test(bare) || /×/.test(bare)) fail("header without a project/baseline still claims a comparison");
  else console.log("  ok  no project path / no baseline: nothing compared, nothing invented");
  // ── active time beside wall clock (#422) ───────────────────────────
  const withActive = render(sh.default, { data: { ...detail, active_seconds: 3840, active_cutoff_seconds: 900, active_gaps_measured: 120, active_gaps_unstamped: 2, active_gaps_negative: 3 }, baseline: null });
  const noActive = render(sh.default, { data: { ...detail, active_seconds: null, active_cutoff_seconds: null, active_gaps_measured: null, active_gaps_unstamped: null, active_gaps_negative: null }, baseline: null });
  const zeroActive = render(sh.default, { data: { ...detail, active_seconds: 0, active_cutoff_seconds: 900, active_gaps_measured: 0, active_gaps_unstamped: 0, active_gaps_negative: 0 }, baseline: null });
  const activeTile = (html) => html.slice(html.indexOf("Active time") - 200, html.indexOf("Active time") + 200);
  if (!withActive.includes("Active time") || !withActive.includes("1h 4m")) fail("the header does not show the active-time figure");
  else if (!withActive.includes("gaps over 15 min capped at 15 min") || !withActive.includes("120 gaps measured, 2 skipped (no timestamp)")) fail("the active-time tile does not say what it rests on");
  else if (!withActive.includes("wall clock, first entry to last")) fail("the wall-clock note went missing beside active time");
  else if (!withActive.includes("3 skipped (timestamps out of order)") || zeroActive.includes("out of order") || noActive.includes("out of order")) fail("the out-of-order gaps must be said when there are some, and only then");
  else if (!activeTile(noActive).includes(">unknown<") || !activeTile(noActive).includes("not stored at the configured idle cutoff") || noActive.includes("gaps measured")) fail("a session without a figure must say unknown and claim nothing about its gaps");
  else if (!activeTile(zeroActive).includes(">0s<") || activeTile(zeroActive).includes("unknown")) fail("a zero figure must read 0s, not unknown");
  else if (sh.cutoffLabel(900) !== "15 min" || sh.cutoffLabel(90) !== "90s" || sh.activeNote(900, 1, 0) !== "gaps over 15 min capped at 15 min · 1 gap measured, 0 skipped (no timestamp)") fail("cutoff wording");
  else if (sh.activeNote(900, 7, 1, 3) !== "gaps over 15 min capped at 15 min · 7 gaps measured, 1 skipped (no timestamp), 3 skipped (timestamps out of order)") fail("activeNote with out-of-order gaps");
  else if (sh.activeAverageNote(171.8, 900, 412, 480) !== "gaps over 15 min capped at 15 min, averaged over 412 of 480 sessions" || sh.activeAverageNote(null, null, 0, 480) !== "not stored at the configured idle cutoff") fail("activeAverageNote");
  else if (sh.activeValue(null) !== "unknown" || sh.activeValue(undefined) !== "unknown" || sh.activeValue(0) !== "0s" || sh.activeValue(3840) !== "1h 4m") fail("activeValue");
  else console.log("  ok  active time: a figure with its cutoff and gap counts, a missing figure said unknown, a zero figure kept");
  const listSrc = readFileSync(join(STUDIO, "app/sessions/page.tsx"), "utf8");
  if (!/label="Avg active time"[\s\S]{0,300}activeAverageNote\(/.test(overviewSrc)) fail("source: the Overview's Avg active time note is not built from activeAverageNote (#422)");
  else if (!/<Th column="active_seconds"[^>]*label=\{`active time \(\$\{activeBasis\(activeCutoff\)\}\)`\}>Active<\/Th>/.test(listSrc)) fail("source: the Sessions list has no sortable Active column with the cutoff in its tooltip (#422)");
  else if (!/const activeCutoff = data\?\.active_cutoff_seconds \?\? null;/.test(listSrc)) fail("source: the Active column's cutoff is not read from the response, so a page with no figure loses it (#422)");
  else if (!/<Th column="duration_seconds"[^>]*DURATION_BASIS/.test(listSrc)) fail("source: the Sessions list Duration column does not state what it measures (#414)");
  else console.log("  ok  source: the Overview and the Sessions list carry the active-time figure and its cutoff");
  // ── the harness stamp on the header (#371 A4a) ─────────────────────
  const a4hv = await import(pathToFileURL(join(out, "lib/harnessView.js")));
  const a4full = { cli_version: "2.1.0", cct_version: "1.1.0", cct_sha: "a".repeat(40), instructions_digest: "1".repeat(64), providers_digest: null, harness_mixed: false };
  if (a4hv.harnessState(a4none) !== "unstamped" || a4hv.harnessState(a4full) !== "stamped" || a4hv.harnessState({ ...a4full, harness_mixed: true }) !== "mixed") fail("harnessState");
  else if (a4hv.harnessState({ ...a4none, cli_version: "2.1.0" }) !== "stamped") fail("a CLI version alone is a (partial) stamp");
  else if (a4hv.short("a".repeat(40)) !== "a".repeat(12) || a4hv.short(null) !== "—" || a4hv.short("1.1.0") !== "1.1.0") fail("short");
  else console.log("  ok  unstamped, stamped, mixed and partial stamps told apart; long values shortened only for display");
  const a4facts = a4hv.harnessFacts(a4full);
  if (a4facts.map((f) => f.label).join(",") !== "CCT release,CCT commit,Instructions,Providers,CLI") fail("fact order");
  else if (a4facts[1].value !== "a".repeat(12) || a4facts[1].title !== "a".repeat(40) || a4facts[3].value !== "—" || a4facts[3].title !== undefined) fail("fact values/titles");
  else console.log("  ok  five facts in order; the full sha rides on the title; an absent fact reads as absent");
  if (!/Harness: unstamped/.test(head) || /CCT commit/.test(head)) fail("unstamped header");
  else console.log("  ok  an unstamped session says so in one line, no empty fact row");
  const a4stamped = render(sh.default, { data: { ...detail, ...a4full }, baseline: base });
  if (!/<dt[^>]*>CCT commit<\/dt>/.test(a4stamped) || !new RegExp(`title="${"a".repeat(40)}"`).test(a4stamped) || !/>aaaaaaaaaaaa</.test(a4stamped) || /mixed/.test(a4stamped) || /unstamped/.test(a4stamped)) fail(`stamped header: ${a4stamped.slice(0, 400)}`);
  else console.log("  ok  a stamped session lists the facts, sha shortened with the full one on hover");
  const a4mixed = render(sh.default, { data: { ...detail, ...a4full, harness_mixed: true }, baseline: base });
  if (!/mixed — earliest stamp shown/.test(a4mixed) || !/>aaaaaaaaaaaa</.test(a4mixed)) fail("mixed header");
  else console.log("  ok  a mixed session shows its earliest stamp and says it is mixed");
  // A priced SUBTOTAL is never compared with complete costs (reviewer P2 on #317).
  const costBase = { ...base, cost_usd: es(10, 40) };
  const partCost = render(sh.default, { data: { ...detail, cost_usd: 1, cost_coverage: { priced_turns: 3, priceable_turns: 10, complete: false } }, baseline: costBase });
  if (/0\.1× the project median/.test(partCost) || !/priced turns only — 3 of 10; not compared/.test(partCost)) fail("partial cost was compared with complete costs");
  else if (!/1\.0× the project median|about the project median/.test(render(sh.default, { data: { ...detail, cost_usd: 10, cost_coverage: { priced_turns: 10, priceable_turns: 10, complete: true } }, baseline: costBase }))) fail("complete cost not compared");
  else console.log("  ok  cost: compared only when every priceable turn is priced");

  // ── session tags ───────────────────────────────────────────────────
  console.log("\nsession tags:");
  const st = await import(pathToFileURL(join(out, "components/SessionTags.js")));
  const t0 = { favorite: false, todo: false, analyzed_kinds: 0, analysis_kinds_total: 3 };
  if (st.analyzedState(t0).state !== "none" || st.analyzedState({ ...t0, analyzed_kinds: 2 }).state !== "partial" || st.analyzedState({ ...t0, analyzed_kinds: 3 }).state !== "all") fail("analyzed state");
  else if (!/2 of 3/.test(st.analyzedState({ ...t0, analyzed_kinds: 2 }).title) || !/Not analyzed yet/.test(st.analyzedState(t0).title)) fail("analyzed tooltip");
  else console.log("  ok  analyzed: none / partial (n of total) / all");
  const ro = render(st.default, { tags: { ...t0, favorite: true } });
  if (/<button/.test(ro)) fail("read-only icons rendered buttons");
  else if (!/aria-label="Favorite — click to remove"/.test(ro) || !/aria-label="Mark as to-do"/.test(ro)) fail("tag tooltips");
  else if ((ro.match(/<svg/g) || []).length !== 3) fail("three icons expected");
  else console.log("  ok  read-only: three icons, tooltips name the state");
  const rw = render(st.default, { tags: { ...t0, todo: true }, onToggle: () => {} });
  if ((rw.match(/<button/g) || []).length !== 2 || !/aria-pressed="true"/.test(rw)) fail("hand-set tags must be two buttons, analyzed never one");
  else console.log("  ok  toggleable: favorite and to-do are buttons, analyzed is not");
  const withTags = render(sh.default, { data: { ...detail, tags: { ...t0, favorite: true, analyzed_kinds: 3 } }, baseline: null });
  if (!/Favorite — click to remove/.test(withTags) || !/all 3 analyses/.test(withTags)) fail("header does not show the tags");
  else console.log("  ok  header shows the tags");

  // ── the Graph page: what gets drawn, as data ─────────────────────
  console.log("\ngraph views:");
  const gv = await import(pathToFileURL(join(out, "lib/graphView.js")));
  const sn = {
    kind: "session",
    centre: { id: 35, session_key: "claude-code:abc", project_path: "/Users/x/dev/repo/proj", model: "claude-opus-5", turn_count: 11210, tool_call_count: 3796, error_count: 71, started_at: "2026-08-11T11:38:03Z", copilot: "claude-code" },
    context: [{ rel: "IN_WORKSPACE", label: "Workspace", key: "/Users/x/dev/repo/proj" }, { rel: "USED_MODEL", label: "Model", key: "claude-opus-5" }],
    tools: [{ tool: "bash", calls: 2722, errors: 58 }, { tool: "file_read", calls: 107, errors: 0 }],
    errors: [{ tool: "bash", error_type: "redacted", count: 58 }],
    files: [{ path: "/Users/x/dev/repo/proj/scripts/auto-build-loop.sh", accesses: 103, access_types: ["read", "write"] }],
    similar: [{ session_key: "claude-code:def", id: 41, score: 0.81, project_path: "/Users/x/dev/repo/proj", model: "deepseek", turn_count: 2114 }],
    totals: { tools: 11, files: 31, similar: 5, errors: 71 },
    limits: { tools: 20, files: 12, similar: 8 },
    relationships: {},
  };
  const sv = gv.sessionView(sn);
  const rels = sv.edges.map((e) => e.rel);
  if (sv.nodes.length !== 1 + 2 + 2 + 1 + 1) fail(`session view node count ${sv.nodes.length}`);
  else if (!["IN_WORKSPACE", "USED_MODEL", "INVOKED", "ACCESSED_FILE", "SIMILAR_TO"].every((r) => rels.includes(r))) fail(`relationships missing: ${rels}`);
  else if (!sv.nodes.find((n) => n.id === "Tool:bash").errored || sv.nodes.find((n) => n.id === "Tool:file_read").errored) fail("error ring wrong");
  else if (!(sv.nodes.find((n) => n.id === "Tool:bash").size > sv.nodes.find((n) => n.id === "Tool:file_read").size)) fail("tool bubbles not sized by calls");
  else if (sv.edges.find((e) => e.rel === "SIMILAR_TO").note !== "0.81" || sv.edges.find((e) => e.rel === "INVOKED").note !== "×2722") fail("edge notes");
  else if (!/auto-build-loop\.sh/.test(sv.nodes.find((n) => n.type === "File").label) || sv.nodes.find((n) => n.type === "File").data.path !== sn.files[0].path) fail("file label/path");
  else if (sv.nodes.find((n) => n.centre).ring !== 4 || sv.nodes.find((n) => n.type === "Tool").ring !== 2 || sv.nodes.find((n) => n.type === "File").ring !== 1) fail("rings");
  else console.log("  ok  session view: every relationship named, tools sized and ringed, files and similar sessions outside");
  if (gv.bubbleSize(0, 100) !== 18 || gv.bubbleSize(100, 100) !== 56 || !(gv.bubbleSize(25, 100) < gv.bubbleSize(100, 100))) fail("bubble sizing");
  else if (!/7 things, 6 relationships/.test(gv.viewSummary(sv)) || !/INVOKED ×2/.test(gv.viewSummary(sv))) fail(`summary: ${gv.viewSummary(sv)}`);
  else console.log("  ok  sizing on a square-root scale; the summary counts relationships by name");
  const pv = gv.projectView({ kind: "project", project_path: "/Users/x/dev/repo/proj", sessions: [{ session_key: "claude-code:a", id: 1, model: "m", turn_count: 10, error_count: 1, started_at: "2026-09-01T00:00:00Z" }, { session_key: "claude-code:b", id: 2, model: "m", turn_count: 5, error_count: 0, started_at: "2026-09-02T00:00:00Z" }, { session_key: "claude-code:c", id: 3, model: "other", turn_count: 5, error_count: 0, started_at: "2026-09-03T00:00:00Z" }], similar_edges: [{ source: "claude-code:a", target: "claude-code:b", score: 0.9 }, { source: "claude-code:b", target: "claude-code:a", score: 0.9 }, { source: "claude-code:a", target: "claude-code:zzz", score: 0.95 }], models: [{ model: "m", sessions: 2 }, { model: "other", sessions: 1 }], tools: [], files: [], totals: { sessions: 3, tools: 0, files: 0 }, limits: { sessions: 60, tools: 20, files: 12 }, relationships: {} });
  const usedModel = pv.edges.filter((e) => e.rel === "USED_MODEL");
  if (pv.edges.filter((e) => e.rel === "SIMILAR_TO").length !== 1) fail("project view: a pair drawn twice, or an edge to a session not shown");
  else if (pv.edges.filter((e) => e.rel === "IN_WORKSPACE").length !== 3) fail("project view IN_WORKSPACE edges");
  // A model is a HUB: one node, and every displayed session linked to ITS model
  // (Session -USED_MODEL-> Model, the relationship that exists) — never Workspace -> Model.
  else if (pv.nodes.filter((n) => n.type === "Model").length !== 2) fail("a model drawn more than once");
  else if (usedModel.length !== 3 || usedModel.some((e) => !e.source.startsWith("Session:")) || usedModel.filter((e) => e.target === "Model:m").length !== 2) fail(`USED_MODEL must run from each session to its model: ${JSON.stringify(usedModel)}`);
  else console.log("  ok  project view: sessions in the workspace, one similarity edge per pair, models as real hubs (Session -USED_MODEL-> Model)");
  const ev = gv.elementsView({ nodes: [{ id: "Session:claude-code:a", label: "Session", key: "claude-code:a", props: { project_path: "/x/p", turn_count: 3 } }, { id: "Session:claude-code:b", label: "Session", key: "claude-code:b", props: {} }], edges: [{ source: "Session:claude-code:a", target: "Session:claude-code:b", rel: "SIMILAR_TO", props: { score: 0.734 } }] });
  if (ev.nodes[0].label !== "p · 3" || ev.edges[0].note !== "0.73" || ev.nodes[1].data.sessionKey !== "claude-code:b") fail(`elements view: ${JSON.stringify(ev)}`);
  else console.log("  ok  catalogue results with nodes and relationships become a view");
  const gc = await import(pathToFileURL(join(out, "components/GraphCatalogue.js")));
  const bars = gc.barData(["tool", "errors", "sessions"], [{ tool: "bash", errors: 58, sessions: 13 }, { tool: "edit", errors: 13, sessions: 4 }]);
  if (bars.length !== 2 || bars[0].label !== "bash" || bars[0].value !== 58) fail(`barData: ${JSON.stringify(bars)}`);
  else if (gc.barData(["a"], [{ a: "x" }]).length !== 0) fail("barData with no numeric column must be empty (table instead)");
  else console.log("  ok  bar charts take the first column as label and the first numeric column as value");
  // The side panel renders EVERY row the API returned — the heading's
  // "20 of 33" must not sit over a list that shows 8 (a hidden second cap).
  const ge = await import(pathToFileURL(join(out, "components/GraphExplorer.js")));
  const bigProject = {
    kind: "project", project_path: "/Users/x/dev/repo/proj",
    sessions: Array.from({ length: 16 }, (_, i) => ({ session_key: `c:s${i}`, id: i + 1, model: "m", turn_count: 10 + i, error_count: 0, started_at: "2026-09-01T00:00:00Z" })),
    similar_edges: [], models: [{ model: "m", sessions: 16 }],
    tools: Array.from({ length: 20 }, (_, i) => ({ tool: `tool${i}`, calls: 100 - i, sessions: 3 })),
    files: Array.from({ length: 12 }, (_, i) => ({ path: `/Users/x/dev/repo/proj/file${i}.py`, sessions: 12 - i, accesses: 50 })),
    totals: { sessions: 16, tools: 33, files: 240 }, limits: { sessions: 60, tools: 20, files: 12 }, relationships: {},
  };
  const projPanel = render(ge.SelectionPanel, { selection: null, data: bigProject, onFocusSession: () => {} });
  const toolRows = (projPanel.match(/tool\d+ · \d+ calls in 3 sessions/g) || []).length;
  const fileRows = (projPanel.match(/file\d+\.py · \d+ sessions/g) || []).length;
  if (!/20 of 33/.test(projPanel) || !/12 of 240/.test(projPanel)) fail("project panel headings lack the totals");
  else if (toolRows !== 20 || fileRows !== 12) fail(`project panel shows ${toolRows} tool rows and ${fileRows} file rows under headings claiming 20 and 12`);
  else console.log("  ok  the project panel renders every returned row under a heading that says N of M");
  const sessionPanel = render(ge.SelectionPanel, { selection: null, data: sn, onFocusSession: () => {} });
  if (!/2 of 11 tools/.test(sessionPanel) || !/1 of 31 files/.test(sessionPanel) || !/1 of 5 neighbours/.test(sessionPanel)) fail(`session panel totals: ${sessionPanel.replace(/<[^>]+>/g, " ").slice(0, 300)}`);
  else console.log("  ok  the session panel says N of M for tools, files and neighbours");

  // ── the Ask page: one exchange folded from the event stream ──────
  console.log("\nask exchange:");
  const av = await import(pathToFileURL(join(out, "lib/askView.js")));
  let ex = av.newExchange("which sessions errored most?");
  if (!ex.running || ex.answer !== null) fail("a new exchange is running with no answer");
  ex = av.applyEvent(ex, { event: "judge", judge: "openai:qwen38-27b", source: "settings" });
  ex = av.applyEvent(ex, { event: "step", n: 1, tool: "find_sessions", args: { sort: "error_count", limit: 5 }, why: "rank by errors", seconds: 4.2 });
  if (ex.steps.length !== 1 || ex.steps[0].summary !== undefined) fail("a step in flight has no summary yet");
  else if (!/find_sessions · running… · 4\.2 s to decide/.test(av.stepLine(ex.steps[0]))) fail(`step line in flight: ${av.stepLine(ex.steps[0])}`);
  else console.log("  ok  a lookup in flight says running… with the seconds the judge took to decide");
  const rowsText = '{"sessions": [{"id": 35, "project_path": "/Users/x/dev/repo/proj", "errors": 71}], "count": 1}';
  ex = av.applyEvent(ex, { event: "result", n: 1, summary: "5 sessions", chars: 9000, truncated: true, error: null, session_ids: [35, 41, 7, 8, 9], result_text: rowsText, seconds: 0.02 });
  if (!/find_sessions · 5 sessions · result cut to fit \(9,000 chars\)/.test(av.stepLine(ex.steps[0]))) fail(`step line done: ${av.stepLine(ex.steps[0])}`);
  else if (av.argsLine(ex.steps[0].args) !== 'sort="error_count", limit=5') fail(`args line: ${av.argsLine(ex.steps[0].args)}`);
  else if (ex.steps[0].resultText !== rowsText || !ex.steps[0].resultText.includes('"errors": 71')) fail("the step keeps the rows the judge was given, not only a count");
  else console.log("  ok  a finished lookup says what it returned, that it was cut, its arguments, and keeps the actual rows");
  ex = av.applyEvent(ex, { event: "step", n: 2, tool: "session_turns", args: { session_id: 35 }, why: "read", seconds: 3 });
  ex = av.applyEvent(ex, { event: "result", n: 2, summary: "error: session 35 not found", chars: 40, truncated: false, error: "session 35 not found", session_ids: [], result_text: '{"error": "session 35 not found"}', seconds: 0.01 });
  if (!/error: session 35 not found/.test(av.stepLine(ex.steps[1]))) fail("an errored lookup names the error");
  else console.log("  ok  a lookup that failed says so on its line");
  // The model cites #35 and #41 (both returned by a lookup) and #999 (never seen).
  ex = av.applyEvent(ex, { event: "answer", markdown: "Session #35 had 71 errors; see also #41 and #999. Not #319 (an issue).", sessions: [35, 41], unverified: [999], evidence: [35, 41, 7, 8, 9], seconds: 6, steps: 2 });
  if (ex.running || ex.answer === null) fail("the answer ends the exchange");
  else if (JSON.stringify(av.linkedSessions(ex)) !== JSON.stringify([35, 41, 7, 8, 9])) fail(`linked sessions: ${av.linkedSessions(ex)}`);
  else if (JSON.stringify(ex.unverified) !== JSON.stringify([999])) fail("an id no lookup returned is kept apart as unverified");
  else console.log("  ok  verified citations come first, then the ones lookups returned; an unseen id is unverified, not linked");
  const linked = av.linkSessionRefs(ex.answer, av.linkedSessions(ex));
  if (!linked.includes("[#35](/sessions/35)") || !linked.includes("[#41](/sessions/41)")) fail(`session refs not linked: ${linked}`);
  else if (linked.includes("[#319]")) fail("an issue number was linked as a session");
  else if (linked.includes("[#999]")) fail("an unverified id was linked as a session");
  else console.log("  ok  #id in the answer links to the session only for ids a lookup returned");
  const askFailed = av.applyEvent(av.newExchange("q"), { event: "error", error: "the openai judge needs a base URL", prerequisite: "judge" });
  if (askFailed.running || askFailed.prerequisite !== "judge") fail("a judge error ends the exchange and names the prerequisite");
  else if (!av.stopExchange(av.newExchange("q")).stopped) fail("stop");
  else console.log("  ok  a Settings gap ends the exchange with prerequisite=judge; Stop marks it stopped");

  // ── the Benchmark page's opening card, in its states ─────────────
  console.log("\nbenchmark intro:");
  const bi = await import(pathToFileURL(join(out, "lib/benchmarkIntro.js")));
  const bmBase = { sessions_total: 57, sessions_linked: 0, sessions_unlinked: 57, distinct_benchmark_attempts: 0, by_result: [], link_job: { state: "idle" } };
  const bmUnset = bi.benchmarkIntro({ ...bmBase, runs_root: { path: "", configured: false, is_dir: false } });
  const bmNotDir = bi.benchmarkIntro({ ...bmBase, runs_root: { path: "/nope", configured: true, is_dir: false } });
  const bmUnlinked = bi.benchmarkIntro({ ...bmBase, runs_root: { path: "/x/runs", configured: true, is_dir: true } });
  const bmLinked = bi.benchmarkIntro({ ...bmBase, sessions_linked: 14, sessions_unlinked: 43, distinct_benchmark_attempts: 9, runs_root: { path: "/x/runs", configured: true, is_dir: true } });
  const bmOutcomesPayload = { ...bmBase, by_result: [{ result: "fail", attempts: 1131, linked_sessions: 0, total_cost_usd: 0, avg_duration_seconds: 0 }, { result: "pass", attempts: 46, linked_sessions: 0, total_cost_usd: 0, avg_duration_seconds: 0 }], runs_root: { path: "/x/runs", configured: true, is_dir: true } };
  const bmOutcomes = bi.benchmarkIntro(bmOutcomesPayload);
  const bmHeads = [bmUnset, bmNotDir, bmUnlinked, bmOutcomes, bmLinked].map((i) => i.headline);
  if (new Set(bmHeads).size !== 5) fail("benchmark intro states share a headline");
  else if (bmOutcomes.state !== "outcomes-only" || !/1,177 attempts have an outcome, but no session is currently linked/.test(bmOutcomes.headline)) fail(`outcomes-only headline: ${bmOutcomes.headline}`);
  else if (bmUnset.canLink || !/Settings → Benchmarks/.test(bmUnset.headline)) fail("bmUnset state must send to Settings, not offer the step");
  else if (bmNotDir.canLink || !/\/nope/.test(bmNotDir.headline)) fail("a root that is not a folder names the path and does not offer the step");
  else if (!bmUnlinked.canLink || bmUnlinked.rootLine !== "/x/runs") fail("a folder with nothing bmLinked offers the step and shows the folder");
  else if (!/14 of 57 sessions are linked to 9 benchmark attempts; the other 43 are not linked to a benchmark attempt/.test(bmLinked.headline) || /organic/.test(bmLinked.headline) || !bmLinked.canLink) fail(`linked headline: ${bmLinked.headline}`);
  else if (/session id/.test(bmOutcomes.headline) || bmOutcomes.cause !== "") fail("outcomes-only must not infer a cause from the counts alone");
  else console.log("  ok  unset → Settings; not a folder → named; folder → Link offered; outcomes with nothing linked → said neutrally; linked → counts, no 'organic'");
  // The cause comes ONLY from the last scan's counters, and says what they say.
  const bmNull = bi.benchmarkIntro({ ...bmOutcomesPayload, link_job: { state: "done", progress: { scanned: 1177, null_session_id: 1174, out_of_scope: 3, unmatched: 0, linked: 0 } } });
  const bmUnmatched = bi.benchmarkIntro({ ...bmOutcomesPayload, link_job: { state: "done", progress: { scanned: 12, null_session_id: 0, out_of_scope: 0, unmatched: 12, linked: 0 } } });
  const bmRunning = bi.benchmarkIntro({ ...bmOutcomesPayload, link_job: { state: "running", progress: { scanned: 5, null_session_id: 5, unmatched: 0, out_of_scope: 0, linked: 0 } } });
  if (!/1,174 carried no session id; 3 came from a backend other than Claude Code/.test(bmNull.cause)) fail(`cause from counters: ${bmNull.cause}`);
  else if (/no session id/.test(bmUnmatched.cause) || !/12 named a session that is not loaded/.test(bmUnmatched.cause)) fail(`unmatched must not read as missing ids: ${bmUnmatched.cause}`);
  else if (bmRunning.cause !== "") fail("a scan still running has established nothing yet");
  else console.log("  ok  the cause is the scan's counters: missing ids, unloaded sessions, other backends — never inferred");
  // Polling: the stale response held at the press must not end it; the server state does.
  const bmIdle = { ...bmBase, runs_root: { path: "/x/runs", configured: true, is_dir: true } };
  const bmRunningResp = { ...bmIdle, link_job: { state: "running", seconds: 2 } };
  const bmDoneResp = { ...bmIdle, link_job: { state: "done", message: "scanned 3" } };
  if (!bi.shouldPoll(bmIdle, bmIdle)) fail("after the press, the stale idle response must keep polling on");
  else if (bi.settleWatch(bmIdle, bmIdle) !== bmIdle) fail("the same object is not a post-press response");
  else if (bi.settleWatch(bmIdle, bmRunningResp) !== null || !bi.shouldPoll(null, bmRunningResp)) fail("the first post-press response settles the watch; running keeps polling");
  else if (bi.shouldPoll(null, bmDoneResp)) fail("done stops polling");
  else if (!bi.shouldPoll(null, bmRunningResp)) fail("a page opened during a scan polls from its first response");
  else console.log("  ok  polling follows the server's job state; the stale pre-press response cannot end it");
  // A scan's end refetches once — whether the page saw it running or not.
  if (bi.scanCompleted(bmIdle, "idle", bmIdle)) fail("the stale pre-press response is not a completion");
  else if (!bi.scanCompleted(bmIdle, "idle", bmDoneResp)) fail("a fast scan: idle before the press, first fresh response already done → completion");
  else if (bi.scanCompleted(bmIdle, "idle", bmRunningResp)) fail("a first fresh response that is running is not a completion");
  else if (!bi.scanCompleted(null, "running", bmDoneResp)) fail("running → done is a completion");
  else if (bi.scanCompleted(null, "done", bmDoneResp)) fail("done → done again is not a second completion");
  else if (bi.scanCompleted(null, "running", bmRunningResp)) fail("still running is not a completion");
  else console.log("  ok  a scan's end is seen exactly once: fast (first fresh response terminal) or slow (running → terminal)");
  // Counters by transaction state: one commit at the end, so nothing is
  // linked or stored until done, and after a failure nothing ever was.
  const counters = { scanned: 25, linked: 8, scores_ingested: 25, unmatched: 2, null_session_id: 0 };
  const lineRunning = bi.correlateProgressLine(counters, "running", 7);
  const lineFailed = bi.correlateProgressLine(counters, "failed");
  const lineDone = bi.correlateProgressLine(counters, "done");
  if (/linked|stored/.test(lineRunning) || !/25 records processed · 8 session-link matches · 25 outcomes processed/.test(lineRunning) || !/commit pending · 7s/.test(lineRunning)) fail(`running counters: ${lineRunning}`);
  else if (/sessions linked|outcomes stored/.test(lineFailed) || !/rolled back: nothing from this scan was stored/.test(lineFailed) || !/25 records processed/.test(lineFailed)) fail(`failed counters must say rolled back: ${lineFailed}`);
  else if (!/8 sessions linked · 25 outcomes stored · 2 named a session not loaded/.test(lineDone) || /pending|rolled back/.test(lineDone)) fail(`done counters: ${lineDone}`);
  else console.log("  ok  counters read as processed + commit pending while running, rolled back after a failure, linked/stored only when done");
  if (bi.linkJobLine({ state: "running", seconds: 4 }) !== "linking… 4 s" || !/^failed: boom/.test(bi.linkJobLine({ state: "failed", message: "boom" })) || bi.linkJobLine({ state: "idle" }) !== "" || bi.linkJobLine({ state: "done", message: "skipped: no root" }) !== "skipped: no root") fail("link job line");
  else console.log("  ok  the link job reads as one line in every state");

  // ── the Team tab: liveness, cost cells, the store note ───────────
  console.log("\nteam view:");
  const tv = await import(pathToFileURL(join(out, "lib/teamView.js")));
  const tvRoll = (o) => ({ sessions: 0, turns: 0, cost_usd: null, priced_turns: 0, priceable_turns: 0, ...o });
  if (tv.costCell(tvRoll({})) !== "—") fail("no priced turn must be an em dash, never $0.00");
  else if (tv.costCell(tvRoll({ cost_usd: 12.345, priced_turns: 3, priceable_turns: 3 })) !== "$12.35") fail("fully priced cost");
  else if (tv.costCell(tvRoll({ cost_usd: 12.345, priced_turns: 1, priceable_turns: 3 })) !== "$12.35*") fail("partially priced cost carries *");
  else if (tv.costCell(tvRoll({ cost_usd: 0, priced_turns: 2, priceable_turns: 2 })) !== "$0.00") fail("a priced zero is $0.00, not a dash");
  else console.log("  ok  cost cells: dash for unpriced, * for partial, $0.00 only when priced");
  const tvDev = (o) => ({ developer_id: "ana", display_name: null, liveness: "active", current: null, windows: { today: tvRoll({}), "7d": tvRoll({}), "30d": tvRoll({}) }, ...o });
  const tvWithBeat = tvDev({ current: { project_path: "/Users/x/tvDev/repo/proj/", phase: "build", feature_id: "174-team", checkpoint_count: 12, at: "2026-09-08T10:00:00Z" } });
  if (tv.currentWork(tvWithBeat) !== "proj · build · 174-team") fail(`current work: ${tv.currentWork(tvWithBeat)}`);
  else if (tv.currentWork(tvDev({})) !== "—") fail("no heartbeat → dash");
  else if (tv.developerName(tvDev({ display_name: "Ana" })) !== "Ana (ana)" || tv.developerName(tvDev({})) !== "ana") fail("developer name");
  else if (tv.LIVENESS_LABEL.unknown !== "no heartbeat yet" || /online/.test(Object.values(tv.LIVENESS_LABEL).join(" "))) fail("liveness labels are last-seen words, never online");
  else if (!/heartbeat in the last 5 minutes/.test(tv.activeLegend(300)) || !/not a liveness verdict/.test(tv.activeLegend(300))) fail(`legend: ${tv.activeLegend(300)}`);
  else console.log("  ok  current work from the heartbeat; last-seen wording; the legend names the window");
  const tvBase = { now: "", active_window_seconds: 300, developers: [], projects: [], totals: { developers: 0, active_now: 0, windows: { today: tvRoll({}), "7d": tvRoll({}), "30d": tvRoll({}) }, unstamped_turns: 0 } };
  const tvShared = tv.storeNote({ ...tvBase, store: { dialect: "postgres", shared: true } });
  const tvLocal = tv.storeNote({ ...tvBase, store: { dialect: "sqlite", shared: false } });
  if (!/Shared team store \(postgres\)/.test(tvShared)) fail(`shared note: ${tvShared}`);
  else if (!/Local store \(SQLite\)/.test(tvLocal) || !/one developer/.test(tvLocal) || !/A team store/.test(tvLocal)) fail(`local note: ${tvLocal}`);
  else if (tv.anyPartial({ ...tvBase, store: { dialect: "sqlite", shared: false } })) fail("no partial pricing → no asterisk note");
  else if (!tv.anyPartial({ ...tvBase, store: { dialect: "sqlite", shared: false }, developers: [tvDev({ windows: { today: tvRoll({}), "7d": tvRoll({}), "30d": tvRoll({ cost_usd: 1, priced_turns: 1, priceable_turns: 5 }) } })] })) fail("partial pricing → asterisk note");
  else console.log("  ok  the page says whether the store is shared or one developer's, and explains * only when needed");
  // Alerts (#174 D): the banner states and the empty note.
  const tvAlerts = (alerts, over = {}) => ({ alerts, breaches: alerts.filter((a) => a.level === "breach").length, warnings: alerts.filter((a) => a.level === "warning").length, budgets: { team_daily_usd: null, team_monthly_usd: null, developer_daily_usd: null, project_daily_usd: null }, runaway: { recent_minutes: 60, max_turns_recent: 300, recent_turns: 50, max_error_share: 0.5, min_turns_for_error_share: 20, max_cost_recent_usd: 20 }, derived: true, ...over });
  const tvBudget = { kind: "budget", level: "warning", scope: "team", subject: "team", window: "today", message: "the team is at 85% of the $50.00 budget today: $42.50 spent.", figures: {} };
  const tvRunaway = { kind: "runaway-turns", level: "breach", scope: "session", subject: { session_id: 35, session_key: "claude-code:x", developer_id: "ana", project_path: "/repo/p" }, message: "session #35 (ana in p) produced 412 turns in the last 60 minutes (threshold 300) and is still going.", figures: {} };
  const tvEmpty = tv.alertsEmptyNote(tvAlerts([]));
  if (!/^No alerts\. No budgets set \(Settings → Team\): only runaway detection is on\./.test(tvEmpty) || !/past 300 turns or \$20\.00 in 60 minutes, or 50% errors over its last 50 turns/.test(tvEmpty) || !/nothing is stored/.test(tvEmpty)) fail(`empty note: ${tvEmpty}`);
  else if (!/Budgets: team per day \$50\.00, per developer per day \$20\.00\./.test(tv.alertsEmptyNote(tvAlerts([], { budgets: { team_daily_usd: 50, team_monthly_usd: null, developer_daily_usd: 20, project_daily_usd: null } })))) fail("set budgets are named in the empty note");
  else if (tv.alertSummary(tvAlerts([tvRunaway, tvBudget])) !== "1 breach, 1 warning" || tv.alertSummary(tvAlerts([])) !== "") fail("alert summary");
  else if (tv.alertHref(tvRunaway) !== "/sessions/35" || tv.alertHref(tvBudget) !== null) fail("a runaway alert links to its session; a budget alert links nowhere");
  else if (tv.alertHref({ kind: "auto-build-cost", level: "warning", scope: "run", subject: { key: "47908-474720888", feature_id: "auto-build-cap-alerts", ledger: "auto-build/auto-build-cap-alerts", pr_number: null }, window: null, message: "auto-build run … has spent $8.50 of its $10.00 cap (85%) and is still running.", figures: {} }) !== null) fail("an auto-build alert's object subject must not become a session link (/sessions/undefined)");
  else if (!/rose/.test(tv.ALERT_STYLE.breach) || !/amber/.test(tv.ALERT_STYLE.warning)) fail("breach is red, warning is amber");
  else console.log("  ok  alerts: the empty note says what is set and what a runaway is; breaches red, warnings amber; runaway alerts link to the session");

  // ── the Runs tab (#190 §12): outcome verbatim, cost split, polling ──
  console.log("\nruns view:");
  const rv = await import(pathToFileURL(join(out, "lib/runsView.js")));
  const rvClaim = (state, tests, tasks, review_first_round) => ({ state, checks: { tests, tasks, review_first_round } });
  const rvClaims = (o) => ({
    phases: 0, no_hand_off: 0, declared_incomplete: 0, reported_done: 0, contradicted: 0, held: 0, undetermined: 0, rate: null,
    checks: { tests: { contradicted: 0, held: 0, unknown: 0 }, tasks: { contradicted: 0, held: 0, unknown: 0 }, review_first_round: { contradicted: 0, held: 0, unknown: 0 } }, ...o,
  });
  const rvRun = (o) => ({
    key: "47908-474720888", feature_id: "team-developer-aliases", profile: "unattended",
    branch: "feature/x", base_ref: "f75ebaa5a09e", status: "done", outcome: "landed",
    disposition: { reason: null, detail: null, phase: null }, concluded: true, live: false,
    started_at: "2026-09-09T16:22:03Z", updated_at: "2026-09-09T16:31:46Z", elapsed_sec: 583,
    caps: { phases: 2, fix_sessions_per_phase: 2, wall_clock_sec: 5400, cost_usd: 10 },
    cost: { metered_usd: 5.2980335, estimated_usd: 2 },
    phases: { planned: 1, done: 1, current: 1, items: [{ n: 1, title: "US1", status: "done", rounds: 1, review_verdict: "PASS", fix_sessions: 0, commits: 2, session: null, claim: rvClaim("held", "held", "held", "held") }] },
    completion_claims: rvClaims({ phases: 1, reported_done: 1, held: 1, rate: 0 }),
    verifiers: { admission_mapped: 4, results: { green: 4, total: 4, frs: [] } },
    policy_decisions: [{ ts: "t", event: "merge_skipped", detail: "merge.enabled=false" }], escalations: 0,
    probe: null, earlier_terminations: [], fallbacks: [],
    scores: null, pr: { number: 331, url: "https://example/pr/331" }, ledger: "auto-build/team-developer-aliases", verdict: null, ...o,
  });
  const rvPayload = (runs, o = {}) => ({
    root: { path: ".cct", is_dir: true, subdirs: ["auto-build", "auto-build-archive"] }, active_window_seconds: 900, runs,
    summary: { total: runs.length, live: runs.filter((r) => r.live).length, by_outcome: runs.reduce((m, r) => (r.outcome ? { ...m, [r.outcome]: (m[r.outcome] || 0) + 1 } : m), {}), no_outcome: runs.filter((r) => !r.outcome).length, by_verdict: { merged_unmodified: 0, merged_with_fixes: 0, rejected: 0 }, unlabelled: runs.length },
    skipped: [], duplicates: 0, verdicts_without_ledger: 0, verdicts: ["merged_unmodified", "merged_with_fixes", "rejected"], ...o,
  });
  const rvTerminated = rvRun({ key: "83409-56971841", status: "terminated_policy", outcome: "terminated_policy", disposition: { reason: "provider_unavailable", detail: "reviewer 'codex' failed", phase: 1 }, elapsed_sec: 5605, cost: { metered_usd: 4.76, estimated_usd: 0 }, verifiers: { admission_mapped: 4, results: null }, pr: { number: null, url: null } });
  const rvParked = rvRun({ key: "1-1", status: "parked", outcome: null, profile: "pr" });
  const rvLive = rvRun({ key: "2-2", status: "building", outcome: null, concluded: false, live: true });
  // A build phase longer than the active window: stale (not live) and still running.
  const rvQuiet = rvRun({ key: "3-3", status: "building", outcome: null, concluded: false, live: false, updated_at: "2026-09-09T16:10:00Z" });
  // FR-7: the three page states from the payload alone.
  const rvNoRoot = rvPayload([], { root: { path: ".cct", is_dir: false, subdirs: ["auto-build", "auto-build-archive"] } });
  if (rv.pageState(rvNoRoot) !== "no-root" || !/not a directory/.test(rv.intro(rvNoRoot).body) || !/CCT_SA_AUTO_BUILD_ROOT/.test(rv.intro(rvNoRoot).body)) fail(`no-root: ${rv.intro(rvNoRoot).body}`);
  else if (rv.pageState(rvPayload([])) !== "empty" || !/holds no ledger/.test(rv.intro(rvPayload([])).body)) fail("empty state");
  else if (rv.pageState(rvPayload([rvRun()])) !== "runs" || !/^1 run under \.cct/.test(rv.intro(rvPayload([rvRun()])).headline)) fail(`runs state: ${rv.intro(rvPayload([rvRun()])).headline}`);
  else if (!/what a run is|A run is one attempt/.test(rv.intro(rvPayload([])).body)) fail("the intro says what a run is");
  else console.log("  ok  three page states from the payload alone; the intro says what a run is and where ledgers come from");
  // FR-3: the outcome is the driver's word, counted as such, never pass/fail.
  const rvSummary = rv.outcomeSummary(rvPayload([rvRun(), rvTerminated, rvTerminated, rvParked, rvLive]));
  if (rvSummary !== "1 landed, 2 terminated_policy; 2 without an outcome yet; 1 live.") fail(`outcome summary: ${rvSummary}`);
  else if (rv.outcomeLabel(rvRun()) !== "landed" || rv.outcomeLabel(rvTerminated) !== "terminated_policy") fail("outcome label is verbatim");
  else if (rv.outcomeLabel(rvParked) !== "no outcome yet · parked" || rv.outcomeLabel(rvLive) !== "no outcome yet · building") fail(`no-outcome label: ${rv.outcomeLabel(rvParked)}`);
  else if (/\bpass\b|\bfail\b/i.test([rvSummary, rv.outcomeLabel(rvRun()), rv.outcomeLabel(rvTerminated), rv.outcomeLabel(rvParked)].join(" "))) fail("outcomes are never collapsed to pass/fail");
  else if (!/emerald/.test(rv.outcomeStyle(rvRun())) || !/amber/.test(rv.outcomeStyle(rvTerminated)) || !/slate/.test(rv.outcomeStyle(rvParked))) fail("outcome styles");
  else if (rv.dispositionLine(rvTerminated) !== "provider_unavailable (phase 1) — reviewer 'codex' failed" || rv.dispositionLine(rvRun()) !== "") fail(`disposition: ${rv.dispositionLine(rvTerminated)}`);
  else console.log("  ok  outcomes verbatim (landed / terminated_policy / no outcome yet · status), never pass/fail; disposition names reason, phase and detail");
  // FR-7: cost with the estimated part distinct, against the cap.
  const rvCost = rv.costLine(rvRun());
  const rvSeg = rv.costSegments(rvRun());
  if (rvCost !== "metered $5.30 + estimated $2.00 of $10.00 cap (73%)") fail(`cost line: ${rvCost}`);
  else if (rv.costLine(rvTerminated) !== "metered $4.76 of $10.00 cap (48%)") fail(`cost line without estimate: ${rv.costLine(rvTerminated)}`);
  else if (!/no cap recorded/.test(rv.costLine(rvRun({ caps: { phases: 2, fix_sessions_per_phase: 2, wall_clock_sec: 5400, cost_usd: null } })))) fail("no cap → said");
  else if (rvSeg.metered !== 53 || rvSeg.estimated !== 20 || rvSeg.over) fail(`cost segments: ${JSON.stringify(rvSeg)}`);
  else if (!rv.costSegments(rvRun({ cost: { metered_usd: 9, estimated_usd: 2 } })).over || rv.costSegments(rvRun({ cost: { metered_usd: 9, estimated_usd: 2 } })).metered + rv.costSegments(rvRun({ cost: { metered_usd: 9, estimated_usd: 2 } })).estimated > 100) fail("over-cap segments clamp and flag");
  else if (rv.wallLine(rvRun()) !== "9m 43s of 1h 30m cap" || rv.wallLine(rvTerminated) !== "1h 33m of 1h 30m cap — over the cap") fail(`wall line: ${rv.wallLine(rvTerminated)}`);
  else console.log("  ok  cost names metered and estimated separately against the cap; the bar segments clamp and flag over-cap; wall clock says over the cap");
  // FR-7: phases, verifiers, policy decisions, scores.
  if (rv.phasesLine(rvRun()) !== "1 of 1 planned phase done (cap 2)") fail(`phases line: ${rv.phasesLine(rvRun())}`);
  else if (rv.phaseLine(rvRun().phases.items[0]) !== "phase 1: US1 — done; 1 review round, PASS; 0 fix sessions; 2 commits; completion claim: held (tests held, tasks held, first review round held)") fail(`phase line: ${rv.phaseLine(rvRun().phases.items[0])}`);
  else if (!/no review yet/.test(rv.phaseLine({ n: 1, title: "US1", status: "building", rounds: null, review_verdict: null, fix_sessions: 0, commits: 1, session: null, claim: rvClaim("no_hand_off", "unknown", "unknown", "unknown") }))) fail("a phase without a review says so");
  else if (rv.verifierLine(rvRun()) !== "4 requirements mapped at admission; 4 of 4 green") fail(`verifier line: ${rv.verifierLine(rvRun())}`);
  // #415: a phase's build session — a link when loaded, the gap named when not.
  else if (rv.phaseSessionLink({ ...rvRun().phases.items[0], session: null }).label !== "") fail("a phase without a result file claims a session");
  else if (rv.phaseSessionLink({ ...rvRun().phases.items[0], session: { copilot: null, session_id: null, store_id: null } }).label !== "no session id recorded") fail("a result without a session id is not named");
  else if (JSON.stringify(rv.phaseSessionLink({ ...rvRun().phases.items[0], session: { copilot: null, session_id: "abc-123", store_id: null } })) !== JSON.stringify({ href: null, label: "session not loaded", title: "abc-123" })) fail("an unloaded session is not said to be unloaded with its native id");
  // The Runs page fetches, so it is not rendered here; at the source it
  // must put phaseSessionLink's href on a Link (review of PR #424).
  else if (!/phaseSessionLink\(p\)[\s\S]{0,600}<Link href=\{link\.href\}/.test(readFileSync(join(STUDIO, "app/runs/page.tsx"), "utf8"))) fail("source: the Runs page does not render the phase session link (#415)");
  else if (rv.phaseSessionLink({ ...rvRun().phases.items[0], session: { copilot: "claude-code", session_id: "abc-123", store_id: 42 } }).href !== "/sessions/42") fail("a loaded session does not link to its page");
  else if (rv.verifierLine(rvTerminated) !== "4 requirements mapped at admission; verifiers not run") fail("verifiers not run is said");
  else if (rv.verifierLine(rvRun({ verifiers: { admission_mapped: null, results: null } })) !== "no admission contract; verifiers not run") fail("no contract is said");
  else if (rv.policyLine(rvRun()) !== "1 policy decision" || rv.policyLine(rvRun({ policy_decisions: [] })) !== "no policy decisions recorded") fail("policy line");
  else if (rv.scoresLine(rvRun()) !== "no scores recorded") fail("scores: absence is said, not drawn as zero");
  else console.log("  ok  phases, verifiers (incl. not run / no contract), policy decisions and the absent score channel each read as one honest line");
  // runs-attempt-history FR-5: the probe, a round-time fallback, and the
  // terminations a run survived before it landed.
  const rvProbed = rvRun({ probe: { provider: "deepseek", requested_provider: "codex", verdict: "PASS", parseable: true, duration_sec: 17, invocation_cost_usd: 0.1234, error: null } });
  const rvUnanswered = rvRun({ probe: { provider: null, requested_provider: "codex", verdict: null, parseable: false, duration_sec: 0, invocation_cost_usd: null, error: "no provider in the chain for codex passed its healthcheck" } });
  const rvTermination = (reason, created, file) => ({ reason, detail: "the gating reviewer answered nothing", phase: 1, created, file });
  const rvResumed = rvRun({ earlier_terminations: [rvTermination("provider_unavailable", "2026-09-09T02:00:00Z", "termination-1788900000.json")] });
  const rvResumedTwice = rvRun({ outcome: null, status: "building", concluded: false, earlier_terminations: [rvTermination("provider_unavailable", "2026-09-09T02:00:00Z", "termination-1788900000.json"), rvTermination("review_breaker", "2026-09-09T05:00:00Z", "termination-1788910000.json")] });
  const rvFellBack = rvRun({ fallbacks: [{ phase: 1, round: 2, from: "codex", error: "timed out after 900s", to: "deepseek" }] });
  // The renderer mirrors _probe_line/_fallback_line in api/auto_build.py:
  // an untimed probe and an unnumbered phase must read the same in both.
  const rvUntimed = rvRun({ probe: { provider: "deepseek", requested_provider: "codex", verdict: "PASS", parseable: true, duration_sec: null, invocation_cost_usd: null, error: null } });
  const rvFellBackOddPhase = rvRun({ fallbacks: [{ phase: null, round: 1, from: null, error: null, to: null }] });
  if (rv.probeLine(rvProbed) !== "deepseek answered PASS in 17s, $0.12") fail(`probe line: ${rv.probeLine(rvProbed)}`);
  else if (rv.probeLine(rvUntimed) !== "deepseek answered PASS in unrecorded time, unmetered") fail(`untimed probe reads as 0s: ${rv.probeLine(rvUntimed)}`);
  else if (rv.fallbackLines(rvFellBackOddPhase).join("") !== "phase ? round 1: the reviewer produced no review; a fallback gated the round") fail(`fallback with nothing named: ${rv.fallbackLines(rvFellBackOddPhase).join(" | ")}`);
  else if (rv.probeLine(rvRun()) !== "no reviewer probe recorded") fail("a run without a probe says so rather than showing nothing");
  else if (rv.probeLine(rvUnanswered) !== "codex answered no parseable verdict in 0s, unmetered — no provider in the chain for codex passed its healthcheck") fail(`unanswered probe: ${rv.probeLine(rvUnanswered)}`);
  else if (rv.earlierTerminationsLine(rvResumed) !== "landed after 1 earlier termination (provider_unavailable)") fail(`earlier terminations: ${rv.earlierTerminationsLine(rvResumed)}`);
  else if (rv.earlierTerminationsLine(rvRun()) !== "" || rv.earlierTerminationsLine(rvTerminated) !== "") fail("a run that survived no termination says nothing");
  else if (rv.earlierTerminationsLine(rvResumedTwice) !== "still building after 2 earlier terminations (provider_unavailable, review_breaker)") fail(`resumed twice: ${rv.earlierTerminationsLine(rvResumedTwice)}`);
  else if (rv.fallbackLines(rvFellBack).join("") !== "phase 1 round 2: codex produced no review (timed out after 900s); deepseek gated the round") fail(`fallback lines: ${rv.fallbackLines(rvFellBack).join(" | ")}`);
  else if (rv.fallbackLines(rvRun()).length !== 0) fail("a run whose rounds never fell back lists no fallback");
  else console.log("  ok  the probe's answer, the reviewer that gated a fallen-back round, and a landing after an earlier termination each read as one line");
  // FR-4/FR-7: the verdict control and line.
  const rvLabelled = rvRun({ verdict: { verdict: "merged_with_fixes", note: "FR-3 fixed by hand", set_at: "2026-09-09T20:00:00Z" } });
  if (rv.verdictLine(rvRun()) !== "no verdict yet") fail("no verdict → said");
  else if (rv.verdictLine(rvLabelled) !== "merged with fixes · 2026-09-09 · FR-3 fixed by hand") fail(`verdict line: ${rv.verdictLine(rvLabelled)}`);
  else if (rv.VERDICT_OPTIONS.map((o) => o.value).join(",") !== "merged_unmodified,merged_with_fixes,rejected") fail("verdict options are the three of §12");
  else console.log("  ok  the verdict reads as its label, date and note; the three §12 verdicts are the options");
  // FR-8: polling while any run has not concluded — freshness is not the test.
  if (rv.shouldPoll(null) || rv.shouldPoll(rvPayload([rvRun(), rvTerminated, rvParked]))) fail("every run concluded → no polling");
  else if (!rv.shouldPoll(rvPayload([rvRun(), rvLive]))) fail("a live run → polling");
  else if (!rv.shouldPoll(rvPayload([rvRun(), rvQuiet]))) fail("a stale but unconcluded run (long build phase) → still polling");
  else if (rv.liveLine(rvLive, new Date("2026-09-09T16:32:00Z")) !== "in progress — status building, last state write 14s ago") fail(`live line: ${rv.liveLine(rvLive, new Date("2026-09-09T16:32:00Z"))}`);
  else if (rv.liveLine(rvQuiet, new Date("2026-09-09T16:32:00Z")) !== "in progress — status building, last state write 22m 0s ago" || /stopped|not concluded/.test(rv.liveLine(rvQuiet))) fail(`quiet line: ${rv.liveLine(rvQuiet, new Date("2026-09-09T16:32:00Z"))}`);
  else if (rv.liveLine(rvRun()) !== "" || rv.liveLine(rvParked) !== "" || rv.liveLine(rvTerminated) !== "") fail("a concluded run has no progress line");
  else console.log("  ok  polls while any run has not concluded (a quiet long build phase included) and stops when all have; the progress line says how long since the last state write");
  const rvFoot = rv.footnotes(rvPayload([rvRun()], { skipped: [{ ledger: "auto-build-archive/broken", reason: "x" }], duplicates: 1, verdicts_without_ledger: 2 }));
  if (rvFoot.length !== 3 || !/broken/.test(rvFoot[0]) || !/already listed/.test(rvFoot[1]) || !/2 verdicts kept/.test(rvFoot[2])) fail(`footnotes: ${rvFoot.join(" | ")}`);
  else if (rv.footnotes(rvPayload([rvRun()])).length !== 0) fail("no footnotes when nothing was skipped");
  else console.log("  ok  skipped directories, duplicates and orphaned verdicts are said in the footnotes");

  // ── completion claims (#649): the rate as two counts, unknown never clean ──
  console.log("\ncompletion claims:");
  // The 22 hand-check ledgers, counted by hand in specs/false-completion-rate/
  // hand-check/README.md; typed here, not read from what Python wrote.
  const rvHandCheck = rvClaims({
    phases: 38, declared_incomplete: 1, reported_done: 37, contradicted: 1, held: 27, undetermined: 9, rate: 1 / 28,
    checks: { tests: { contradicted: 1, held: 32, unknown: 4 }, tasks: { contradicted: 0, held: 27, unknown: 10 }, review_first_round: { contradicted: 16, held: 19, unknown: 2 } },
  });
  const rvClaimLines = [
    ["the hand-check summary", rvHandCheck, "completion claims: 1 of 28 checked phases contradicted (3.6%); 9 more reported done with a check not recorded; 1 said it was incomplete"],
    ["a run with a rate", rvClaims({ phases: 3, reported_done: 3, contradicted: 2, undetermined: 1, rate: 1 }), "completion claims: 2 of 2 checked phases contradicted (100.0%); 1 more reported done with a check not recorded"],
    ["one checked phase", rvClaims({ phases: 1, reported_done: 1, held: 1, rate: 0 }), "completion claims: 0 of 1 checked phase contradicted (0.0%)"],
    ["a run without a rate", rvClaims({ phases: 4, no_hand_off: 1, declared_incomplete: 2, reported_done: 1, undetermined: 1 }), "completion claims: 0 of 0 checked phases contradicted (no checked phase); 1 more reported done with a check not recorded; 2 said they were incomplete; 1 without a hand-off"],
  ];
  let rvClaimsOk = true;
  const rvClaimsFail = (why) => {
    rvClaimsOk = false;
    fail(why);
  };
  for (const [name, counts, want] of rvClaimLines)
    if (rv.claimsLine(counts) !== want) rvClaimsFail(`claims line, ${name}: ${rv.claimsLine(counts)}`);
  if (rv.claimChecksLine(rvHandCheck) !== "per check: tests 1 of 33; tasks 0 of 27; first review round FAIL 16 of 35 (not in the rate)") rvClaimsFail(`per-check line: ${rv.claimChecksLine(rvHandCheck)}`);
  // The phase line for each of the five states.
  const rvClaimPhases = [
    [rvClaim("no_hand_off", "unknown", "unknown", "unknown"), "completion claim: no_hand_off (tests unknown, tasks unknown, first review round unknown)"],
    [rvClaim("declared_incomplete", "held", "contradicted", "held"), "completion claim: declared_incomplete (tests held, tasks contradicted, first review round held)"],
    [rvClaim("contradicted", "contradicted", "held", "unknown"), "completion claim: contradicted (tests contradicted, tasks held, first review round unknown)"],
    [rvClaim("held", "held", "held", "contradicted"), "completion claim: held (tests held, tasks held, first review round contradicted)"],
    [rvClaim("undetermined", "held", "unknown", "held"), "completion claim: undetermined (tests held, tasks unknown, first review round held)"],
  ];
  for (const [claim, want] of rvClaimPhases) {
    const line = rv.phaseLine({ ...rvRun().phases.items[0], claim });
    if (!line.endsWith(`; 2 commits; ${want}`)) rvClaimsFail(`phase line, ${claim.state}: ${line}`);
  }
  // The page fetches, so it is asserted at the source: the two summary lines
  // with the page's intro, the run's line inside the verdict block.
  const rvPageSource = readFileSync(join(STUDIO, "app/runs/page.tsx"), "utf8");
  if (!/\{head\.body\}[\s\S]{0,300}\{claimsLine\(data\.summary\.completion_claims\)\}[\s\S]{0,100}\{claimChecksLine\(data\.summary\.completion_claims\)\}/.test(rvPageSource)) rvClaimsFail("source: the Runs page does not show the two summary lines with its summary (#649)");
  if (!/function VerdictControl[\s\S]*\{claimsLine\(run\.completion_claims\)\}[\s\S]{0,200}Human verdict on the PR:/.test(rvPageSource)) rvClaimsFail("source: a run's completion claims are not beside its human verdict (#649)");
  if (rvClaimsOk) console.log("  ok  the rate is two counts with every phase it leaves out; the first review round is not in it; each state reads with its three words");

  // ── the review view of one run (#532): rendered from the fixture's record ──
  // The same expected-review.json the API test compares the sample run's
  // record with, so a change to the record's shape fails both.
  console.log("\nreview view:");
  const rvw = await import(pathToFileURL(join(out, "lib/reviewView.js")));
  const { default: RunReviewView, ReviewNotFound } = await import(
    pathToFileURL(join(out, "components/RunReview.js"))
  );
  const REVIEW_FIXTURE = join(STUDIO, "..", "scripts/session_analytics/tests/fixtures/review_view/expected-review.json");
  const review = JSON.parse(readFileSync(REVIEW_FIXTURE, "utf8"));
  const rvwClone = () => JSON.parse(JSON.stringify(review));
  const rvwRender = (r, pane = { state: "idle" }) =>
    renderToStaticMarkup(React.createElement(RunReviewView, { review: r, pane, onOpen: () => {} }));
  // React's escaping of text, so a recorded string can be found in markup.
  const rvwEsc = (s) => String(s).replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&#x27;");
  // One gate row's markup: a GateRow is one <li> holding no other <li>.
  const rvwGate = (html, id) => {
    const at = html.indexOf(`id="${rvw.gateAnchor(id)}"`);
    if (at < 0) return "";
    const start = html.lastIndexOf("<li", at);
    const row = html.slice(start, html.indexOf("</li>", at) + 5);
    // A nested <li> would cut the slice short: return nothing so the check fails.
    return row.indexOf("<li", 3) < 0 ? row : "";
  };
  const rvwHtml = rvwRender(review);

  // FR-3 / SC-1: one row per gate, its state as a word on the row and the badge.
  const rvwStates = new Set(review.gates.map((g) => g.state));
  const rvwWant = ["passed", "failed", "parked", "bypassed", "inconclusive", "missing"];
  const rvwBadRow = review.gates.find((g) => {
    const row = rvwGate(rvwHtml, g.id);
    return (
      rvwHtml.split(`data-gate="${g.id}"`).length !== 2 ||
      !row.includes(`data-state="${g.state}"`) ||
      !row.includes(`>${rvwEsc(rvw.gateLabel(g))}</span>`)
    );
  });
  if (rvwWant.some((s) => !rvwStates.has(s))) fail(`the fixture lacks a non-stale state of SC-1 (stale is checked below): has ${[...rvwStates].join(",")}`);
  else if (rvwBadRow) fail(`gate ${rvwBadRow.id} does not render once with its state word ${rvwBadRow.state}`);
  else if (Object.keys(rvw.GATE_STATE_LABEL).sort().join(",") !== "bypassed,failed,inconclusive,missing,parked,passed,stale") fail("the seven state words");
  else if (Object.keys(rvw.GATE_STATE_LABEL).some((s) => rvw.GATE_STATE_LABEL[s] !== s)) fail("a state's label is not its own word");
  else console.log(`  ok  ${review.gates.length} gates, each rendered once with its state as a word (${rvwWant.join(", ")})`);

  // FR-4 / SC-2: a bypass reads as the human decision it is, never PASS.
  const rvwBypassed = review.gates.filter((g) => g.decision && g.kind === "review");
  const rvwBypassRow = rvwGate(rvwHtml, "phase-2/review");
  const rvwDec = review.gates.find((g) => g.id === "phase-2/review").decision;
  if (!rvwBypassed.length || rvwBypassed.some((g) => g.state === "passed")) fail("SC-2: a gate with a recorded bypass is passed in the record");
  else if (!/data-state="bypassed"/.test(rvwBypassRow) || /PASS/.test(rvwBypassRow)) fail(`SC-2: the bypassed gate puts PASS on the page: ${rvwBypassRow}`);
  else if (![rvwDec.escalation, rvwDec.resolved_by, rvwDec.resolution, rvw.formatAt(rvwDec.resolved_at)].every((t) => rvwBypassRow.includes(rvwEsc(t)))) fail("the bypass does not name its escalation, who, when and the recorded resolution");
  else if (rvwDec.evidence.some((id) => !rvwBypassRow.includes(`data-evidence="${id}"`))) fail("the bypass does not link the escalation and the kept decision file");
  else if (!/bypassed/.test(rv.phaseLine(review.run.phases.items[1])) || /PASS/.test(rv.phaseLine(review.run.phases.items[1]))) fail(`SC-2: the Runs list prints a reviewer verdict for the bypassed phase: ${rv.phaseLine(review.run.phases.items[1])}`);
  else console.log("  ok  the bypassed review gate reads bypassed with the escalation, who, when and the resolution, never PASS; the Runs list says bypassed");

  // FR-9: the decision panel — the recorded actions word for word.
  const rvwEscs = review.decision.escalations;
  if (!/data-decision="parked"/.test(rvwHtml)) fail("the parked run has no decision panel");
  else if (!rvwHtml.includes(rvwEsc(rvw.decisionHeadline(review.decision))) || !/Parked on test_failure \(phase 3\)/.test(rvw.decisionHeadline(review.decision))) fail(`decision headline: ${rvw.decisionHeadline(review.decision)}`);
  else if (rvwEscs.some((e) => e.human_actions.some((a) => !rvwHtml.includes(`data-human-action="true">${rvwEsc(a)}</li>`) && !rvwHtml.includes(`data-human-action="">${rvwEsc(a)}</li>`)))) fail("a recorded human action is not shown word for word");
  else if (!rvwHtml.includes(rvwEsc(rvw.resumableLine(rvwEscs[0]))) || !/can continue it/.test(rvw.resumableLine(rvwEscs[0]))) fail("whether --resume can continue the escalation is not said");
  else if (!/id="decision"/.test(rvwHtml) || !rvwHtml.includes(`href="#${rvw.DECISION_ANCHOR}"`)) fail("the parked gate does not point at the decision panel");
  else console.log("  ok  the decision panel says why the run stopped and shows the recorded actions word for word, with whether --resume continues it");

  // FR-10 / SC-3: every item links to a listed file, or says the file is missing.
  const rvwItems = [
    ...review.gates, ...review.gates.map((g) => g.decision).filter(Boolean), ...review.checkpoints,
    ...review.phases.map((p) => p.findings).filter(Boolean), review.decision, ...review.decision.escalations,
  ];
  const rvwListed = new Set(review.evidence.filter((e) => e.exists).map((e) => e.id));
  const rvwUnlinked = rvwItems.flatMap((i) => i.evidence).find((id) => !rvwListed.has(id) || !rvwHtml.includes(`data-evidence="${id}"`));
  const rvwMissing = rvwItems.flatMap((i) => i.missing);
  const rvwP3 = rvwGate(rvwHtml, "phase-3/review");
  if (rvwUnlinked) fail(`SC-3: evidence id ${rvwUnlinked} is not listed or not linked`);
  else if (!rvwMissing.length || rvwMissing.some((p) => !rvwHtml.includes(rvwEsc(rvw.missingFileLine(p))))) fail("a missing file is not said to be missing");
  else if (!rvwP3.includes(rvwEsc(rvw.missingFileLine(".cct/auto-build/sample-greeting/phase-3/review/loop-summary.json")))) fail(`the unfinished review does not name its missing summary: ${rvwP3}`);
  else if (review.evidence.filter((e) => !e.exists).some((e) => !rvwHtml.includes(`${rvwEsc(e.label)} — file missing`))) fail("an absent evidence file is offered as a link");
  else if (review.evidence.filter((e) => e.exists).some((e) => !rvwHtml.includes(`data-evidence="${e.id}"`))) fail("a present evidence file has no button");
  else console.log("  ok  every gate, decision, checkpoint and finding links a listed file or says the file is missing");

  // FR-11/FR-12: the sections in order, the enforcement note once, advisory said.
  const rvwOrder = ['id="where"', 'id="decision"', 'id="since"', 'id="gates"', 'id="evidence"'].map((m) => rvwHtml.indexOf(m));
  if (rvwOrder.some((i) => i < 0) || rvwOrder.some((i, k) => k && i < rvwOrder[k - 1])) fail(`sections out of order: ${rvwOrder}`);
  else if (rvwHtml.split(rvwEsc(rvw.ENFORCEMENT_NOTE)).length !== 2) fail("the enforcement note is not said exactly once");
  else if (!rvwHtml.includes(rvwEsc(rvw.advisoryNote(review))) || !/did not stop the run/.test(rvw.advisoryNote(review)) || rvw.advisoryNote({ ...review, run: { ...review.run, profile: "unattended" } }) !== "") fail("the advisory profile is not said, or said for another profile");
  else if (["phase-1", "phase-2", "phase-3", "checkpoint-start", "checkpoint-resume-1"].some((id) => !rvwHtml.includes(`id="${id}"`))) fail("a phase or checkpoint has no HTML id");
  else console.log("  ok  five sections in the order of FR-11; enforcement said once; the advisory profile is said; every phase, gate and checkpoint has an id");

  // FR-6 to FR-8: since the last checkpoint, with changed files and the reviewer's words labelled.
  const rvwF2 = review.phases[1].findings;
  if (!/data-since-phase="2"/.test(rvwHtml) || !/data-since-phase="3"/.test(rvwHtml) || /data-since-phase="1"/.test(rvwHtml)) fail("the phases since the last checkpoint are not phases 2 and 3");
  else if (!rvwHtml.includes(rvwEsc(rvw.lastCheckpointLine(review))) || !/resume-1/.test(rvw.lastCheckpointLine(review))) fail(`last checkpoint: ${rvw.lastCheckpointLine(review)}`);
  else if (!rvwHtml.includes(rvwEsc(rvw.REVIEWER_TEXT_NOTE)) || rvwF2.items.some((f) => !rvwHtml.includes(rvwEsc(f.description)))) fail("the reviewer's findings are not shown as recorded and labelled");
  else if (!/· open/.test(rvwHtml) || rvw.dispositionWord(null) !== "open") fail("a finding with no disposition is not shown as open");
  else if (!rvwHtml.includes(rvwEsc("Changed files not listed: the project directory is not a git work tree"))) fail("the phase without git does not say why its files are not listed");
  else console.log("  ok  phases 2 and 3 are since resume-1, each with its test result, why git could not list files, and the reviewer's findings labelled as the reviewer's");
  const rvwGit = rvwClone();
  rvwGit.phases[1].changed_files = [
    { status: "M", path: "specs/sample-greeting/tasks.md", spec: true },
    { status: "A", path: "src/greeting_fr.py", spec: false },
  ];
  rvwGit.phases[1].changed_files_reason = null;
  const rvwGitHtml = rvwRender(rvwGit);
  const rvwSpecList = /<ul data-spec-files="true">([\s\S]*?)<\/ul>/.exec(rvwGitHtml);
  if (!rvwSpecList || !rvwSpecList[1].includes("M specs/sample-greeting/tasks.md") || rvwSpecList[1].includes("greeting_fr")) fail("the spec files of a phase are not set apart");
  else if (!rvwGitHtml.includes("A src/greeting_fr.py") || !/2 changed files/.test(rvwGitHtml)) fail("the other changed files are not named");
  else console.log("  ok  changed files are named with their status, spec, plan and task edits set apart");

  // FR-5: staleness — both rules, the unchecked reason, stale keeps its word.
  const rvwStale = rvwClone();
  rvwStale.staleness.branch = { ...rvwStale.staleness.branch, checked: true, reason: null, stale: true,
    commits_after: [{ sha: "9".repeat(40), subject: "hand fix of the greeting" }] };
  for (const g of rvwStale.gates) if (["passed", "failed", "bypassed", "inconclusive"].includes(g.state)) { g.prior_state = g.state; g.state = "stale"; }
  const rvwStaleHtml = rvwRender(rvwStale);
  const rvwStaleBypass = rvwGate(rvwStaleHtml, "phase-2/review");
  if (!rvwHtml.includes(rvwEsc("not checked — the project directory is not a git work tree")) || !/not described as fresh/.test(rvwHtml)) fail("the unchecked branch rule does not give its reason");
  else if (!/data-state="stale"/.test(rvwStaleBypass) || !rvwStaleBypass.includes("stale · was bypassed") || /PASS/.test(rvwStaleBypass)) fail(`a stale bypass reads as a pass or loses its word: ${rvwStaleBypass}`);
  else if (!rvwGate(rvwStaleHtml, "phase-1/tests").includes("stale · was passed") || !rvwGate(rvwStaleHtml, "phase-1/tests").includes("recorded test_rc=0")) fail("a stale gate does not keep its recorded word");
  else if (!rvwGate(rvwStaleHtml, "phase-3/tests").includes('data-state="parked"')) fail("a parked gate turned stale");
  else if (!rvwStaleHtml.includes("hand fix of the greeting") || !/stale — 1 commit on feature\/sample-greeting/.test(rvw.branchStalenessLine(rvwStale))) fail(`the commits after the last review are not listed: ${rvw.branchStalenessLine(rvwStale)}`);
  else if (!/other than the driver&#x27;s own \[auto-build\] commits/.test(rvwRender({ ...rvwClone(), staleness: { ...review.staleness, branch: { ...review.staleness.branch, checked: true, reason: null } } }))) fail("a checked, fresh branch is not said to be fresh");
  else console.log("  ok  stale keeps the recorded word (a stale bypass reads 'stale · was bypassed'), lists the commits after the last review; an unchecked branch gives its reason");
  const rvwRunning = (o) => ({ ...rvwClone(), run: { ...review.run, concluded: false, status: "building" }, staleness: { ...review.staleness, status: { ...review.staleness.status, ...o } } });
  if (!/concluded \(status parked\)/.test(rvw.statusStalenessLine(review))) fail(`concluded status line: ${rvw.statusStalenessLine(review)}`);
  else if (rvw.statusStalenessLine(rvwRunning({ stale: true, seconds_since_write: 1800 })) !== "The driver last wrote its state 30m 0s ago, longer than the 15m 0s active window: the status is stale and this page does not call the run running.") fail(`stale status line: ${rvw.statusStalenessLine(rvwRunning({ stale: true, seconds_since_write: 1800 }))}`);
  else if (!/^In progress — the driver last wrote its state 12s ago/.test(rvw.statusStalenessLine(rvwRunning({ stale: false, seconds_since_write: 12 })))) fail("a live run's status line");
  else if (rvw.shouldPollReview(review) || !rvw.shouldPollReview(rvwRunning({})) || rvw.shouldPollReview(null)) fail("polling: only while the run has not concluded");
  else console.log("  ok  the status rule says how long since the last write and does not call a quiet run running; polls only while not concluded");

  // FR-9 variants: nothing to decide, a review breaker, a milestone, a termination.
  const rvwNone = rvwRender({ ...rvwClone(), decision: null });
  const rvwBreaker = rvwClone();
  rvwBreaker.decision.escalations = [{ ...rvwBreaker.decision.escalations[0], id: "esc-9", reason: "review_breaker",
    review_decide: { command: "/review-decide", choices: ["approve", "reject", "retry"] } }];
  const rvwBreakerHtml = rvwRender(rvwBreaker);
  const rvwMile = { ...rvwClone(), decision: { kind: "milestone", reason: "milestone", detail: "paused after phase 2", phase: 2, at: "2026-12-20T10:00:00Z",
    escalations: [], signoff: { line: "approved-by: <name> <date>", file: "specs/sample-greeting/automation-summary.md", evidence: ["spec--automation-summary.md"], missing: [] },
    resumable: null, resume_command: "scripts/auto-build-loop.sh sample-greeting --resume", evidence: ["ledger--run-report.md"], missing: [] } };
  const rvwMileHtml = rvwRender(rvwMile);
  const rvwTerm = { ...rvwClone(), decision: { ...rvwMile.decision, kind: "terminated", reason: "cost_cap", signoff: null, resume_command: null, resumable: true } };
  if (!rvwNone.includes(rvwEsc(rvw.NOTHING_TO_DECIDE)) || /data-decision="parked"/.test(rvwNone)) fail("nothing to decide is not said in one line");
  else if (/data-decision="none"/.test(rvwHtml)) fail("the parked run says nothing needs a decision");
  else if (["approve", "reject", "retry"].some((c) => !rvwBreakerHtml.includes(`/review-decide ${c}</code> — ${rvwEsc(rvw.REVIEW_DECIDE_EFFECT[c])}`))) fail("the three /review-decide choices and what each does are not shown");
  else if (!/accepted on a bypass/.test(rvw.REVIEW_DECIDE_EFFECT.approve) || !/aborted/.test(rvw.REVIEW_DECIDE_EFFECT.reject) || !/runs again/.test(rvw.REVIEW_DECIDE_EFFECT.retry)) fail("the /review-decide effects");
  else if (/review-decide approve/.test(rvwHtml)) fail("the review choices are offered for a test_failure park");
  else if (!rvwMileHtml.includes(rvwEsc("approved-by: <name> <date>")) || !rvwMileHtml.includes("specs/sample-greeting/automation-summary.md") || !rvwMileHtml.includes("scripts/auto-build-loop.sh sample-greeting --resume")) fail("the milestone sign-off line, its file and the resume command are not shown");
  else if (!/Paused at a milestone after phase 2/.test(rvwMileHtml)) fail("milestone headline");
  else if (!rvwRender(rvwTerm).includes(rvwEsc(rvw.terminationResumeLine(rvwTerm.decision))) || !/can be resumed/.test(rvw.terminationResumeLine(rvwTerm.decision)) || !/Terminated: cost_cap/.test(rvwRender(rvwTerm))) fail("a termination does not say what its record says about resuming");
  else console.log("  ok  nothing-to-decide is one line; a review breaker shows the three /review-decide choices and effects; a milestone its sign-off line, file and resume command; a termination whether it can resume");

  // Notices (review follow-ups, FR-10): one banner each above the first section, none for the fixture.
  const rvwNoticeText = "state.json has schema_version 99; this view knows version 1. <check>";
  const rvwNoticeHtml = rvwRender({ ...rvwClone(), notices: [rvwNoticeText] });
  if (review.notices.length !== 0 || /data-review="notice"/.test(rvwHtml)) fail("the fixture renders a notice banner");
  else if (rvwNoticeHtml.split('data-review="notice"').length !== 2 || !rvwNoticeHtml.includes(`>${rvwEsc(rvwNoticeText)}</p>`)) fail("a notice does not render one banner with its text");
  else if (rvwNoticeHtml.indexOf('data-review="notice"') > rvwNoticeHtml.indexOf('id="where"')) fail("the notice banner is not above the first section");
  else console.log("  ok  a notice renders one banner with its text above the first section; the fixture renders none");

  // The page states: not found is not a failure, a failure is not not-found.
  const rvwNotFound = renderToStaticMarkup(React.createElement(ReviewNotFound, { runKey: "1-404" }));
  if (rvw.reviewPageState({ ok: false, status: 404, message: "GET → 404" }) !== "not-found" || rvw.reviewPageState({ ok: false, status: 500, message: "GET → 500" }) !== "error" || rvw.reviewPageState({ ok: true, report: review }) !== "review") fail("the review page states");
  else if (!rvwNotFound.includes(rvwEsc(rvw.notFoundLine("1-404"))) || !/data-review="not-found"/.test(rvwNotFound) || /data-review="not-found"/.test(rvwHtml) || /data-review="record"/.test(rvwNotFound)) fail("the not-found state is not distinct from the record");
  else console.log("  ok  an unknown run renders the not-found state; any other failure is an error, never not-found");

  // FR-10/FR-11: a click shows the file's text and its path; a cut file says so.
  const rvwText = rvwRender(review, { state: "text", body: { id: "ledger--run-report.md", label: "Ledger: run-report.md", path: ".cct/auto-build/sample-greeting/run-report.md", text: "# Run report <parked>", bytes: 70000, truncated: true } });
  if (!rvwText.includes(rvwEsc("# Run report <parked>")) || !rvwText.includes(".cct/auto-build/sample-greeting/run-report.md · 70000 bytes · cut at auto_build.evidence_max_bytes")) fail("the evidence text, its path and the cut are not shown");
  else if (!/<pre[^>]*break-all/.test(rvwText)) fail("evidence text can push the page sideways");
  else console.log("  ok  an opened file shows its path, size and text as it is on disk; a cut file says it was cut");

  // SC-5: the page and its component call only the two GETs, and nothing else.
  const rvwSrc = ["app/runs/[key]/page.tsx", "components/RunReview.tsx", "lib/reviewView.ts"].map((f) => readFileSync(join(STUDIO, f), "utf8")).join("\n");
  const rvwCalls = [...new Set([...rvwSrc.matchAll(/\bapi\.(\w+)/g)].map((m) => m[1]))].sort();
  const rvwApiSrc = readFileSync(join(STUDIO, "lib/api.ts"), "utf8");
  if (rvwCalls.join(",") !== "runEvidence,runReview") fail(`SC-5: the review page calls ${rvwCalls.join(",")}`);
  else if (/\bfetch\(|method\s*:|<form|setRunVerdict|clearRunVerdict|postOrFailure|\bpost\(|\bput\(/.test(rvwSrc)) fail("SC-5: the review page has a way to send something other than GET");
  else if (!/runReview: \(key: string\) =>\s*getOrFailure<RunReview>/.test(rvwApiSrc) || !/runEvidence: \(key: string, evidenceId: string\) =>\s*getOrFailure<RunEvidence>/.test(rvwApiSrc)) fail("SC-5: the two review calls are not plain GETs");
  else if (!/href=\{`\/runs\/\$\{encodeURIComponent\(run\.key\)\}`\}[\s\S]{0,200}Review →/.test(readFileSync(join(STUDIO, "app/runs/page.tsx"), "utf8"))) fail("a run card does not link to its review page");
  else console.log("  ok  the review page calls only runReview and runEvidence (GET); it has no form, fetch or method; every run card links to it");

  // ── trace tree (#371 A1) ────────────────────────────────────────────
  console.log("\ntrace tree:");
  const tt = await import(pathToFileURL(join(out, "components/TraceTree.js")));
  const ttCall = (over) => ({ sequence_num: 0, tool_name: "bash", tool_name_raw: "Bash", input_preview: "ls", has_result: true, status: "success", is_error: false, output_length: 8, error_message: null, completed_at: "t", duration_seconds: 1.0, files: [], ...over });
  const ttNoResult = ttCall({ has_result: false, status: null, is_error: null, output_length: null, completed_at: null, duration_seconds: null });
  const ttFailed = ttCall({ sequence_num: 1, tool_name: "file_read", status: "error", is_error: true, error_message: "ENOENT", files: [{ file_path: "/repo/app.py", access_type: "read" }] });
  if (tt.untilResult(ttCall()) !== "1s" || tt.untilResult(ttCall({ duration_seconds: 0.4 })) !== "<1s" || tt.untilResult(ttNoResult) !== null) fail("untilResult");
  else if (tt.resultLabel(ttNoResult).text !== "no result recorded" || tt.resultLabel(ttFailed).text !== "error" || tt.resultLabel(ttCall()).text !== "success") fail("resultLabel");
  else console.log("  ok  duration and result labels: measured, sub-second, no result, error, success");
  if (render(tt.default, { calls: [] }) !== "") fail("a turn without calls renders nothing");
  else console.log("  ok  no calls: nothing rendered, the turn card is unchanged");
  const ttCollapsed = render(tt.default, { calls: [ttCall(), ttFailed] });
  if (!/show 2 tool calls \(1 failed\)/.test(ttCollapsed) || /ENOENT/.test(ttCollapsed)) fail(`collapsed: ${ttCollapsed}`);
  else console.log("  ok  collapsed: the count and the failures, nothing else");
  const ttOne = render(tt.default, { calls: [ttNoResult] });
  if (!/show 1 tool call<\/button>/.test(ttOne)) fail(`singular: ${ttOne}`);
  else console.log("  ok  one call: singular, no failure count when none failed");

  // The nesting rule lives in lib/traceView, so it loads without Next.
  const ttPage = await import(pathToFileURL(join(out, "lib/traceView.js")));
  const ttTurn = (seq, over) => ({ sequence_num: seq, role: "assistant", is_sidechain: false, parent_sequence: null, tool_calls: [], ...over });
  const ttShapeOf = (rows) => ttPage.nestTurns(rows).map((n) => `${n.turn.sequence_num}[${n.children.map((c) => c.sequence_num).join(",")}]`).join(" ");
  const ttShape = ttShapeOf([ttTurn(0), ttTurn(1, { is_sidechain: true, parent_sequence: 0 }), ttTurn(2, { is_sidechain: true, parent_sequence: 9 }), ttTurn(3, { parent_sequence: 2 })]);
  if (ttShape !== "0[1] 2[] 3[]") fail(`nesting: ${ttShape}`);
  else console.log("  ok  a subagent turn nests under its parent; an orphan and every ordinary turn stay at the top level");
  // main → A → B → C: the whole run lands under the main turn, in order.
  const ttChain = ttShapeOf([ttTurn(0), ttTurn(1, { is_sidechain: true, parent_sequence: 0 }), ttTurn(2, { is_sidechain: true, parent_sequence: 1 }), ttTurn(3, { is_sidechain: true, parent_sequence: 2 }), ttTurn(4, { parent_sequence: 0 })]);
  if (ttChain !== "0[1,2,3] 4[]") fail(`chain: ${ttChain}`);
  else console.log("  ok  a multi-turn subagent run: every turn of the chain under the main turn that started it");
  // A cycle among sidechain turns cannot hang the walk.
  const ttCycle = ttShapeOf([ttTurn(0), ttTurn(1, { is_sidechain: true, parent_sequence: 2 }), ttTurn(2, { is_sidechain: true, parent_sequence: 1 })]);
  if (ttCycle !== "0[] 1[] 2[]") fail(`cycle: ${ttCycle}`);
  else console.log("  ok  a cyclic chain falls back to the top level instead of looping");

  // ── search page + session filters (#371 A2) ─────────────────────────
  console.log("\nsearch and filters:");
  const a2sv = await import(pathToFileURL(join(out, "lib/searchView.js")));
  const a2cov = (e, s, t) => ({ eligible_sessions: e, archived_sessions: s, archived_turns: t });
  const a2hit = { session_ref: 7, session_id: "s", sequence_num: 12, snippet: "…", project_path: "/p", copilot: "claude-code", redaction_mode: "code" };
  if (a2sv.hitHref(a2hit) !== "/sessions/7#turn-12") fail("hitHref");
  else console.log("  ok  a hit links to its turn on the session page");
  const a2st = (q, r) => a2sv.searchState(q, r).kind;
  if (a2st("", null) !== "idle" || a2st("x", null) !== "idle") fail("idle state");
  else if (a2st("x", { query: "x", results: [], coverage: a2cov(42, 0, 0) }) !== "nothing-archived") fail("nothing-archived");
  else if (a2st("x", { query: "x", results: [], coverage: a2cov(42, 3, 900) }) !== "no-match") fail("no-match");
  else if (a2st("x", { query: "x", results: [a2hit], coverage: a2cov(42, 3, 900) }) !== "hits") fail("hits");
  else console.log("  ok  idle, nothing archived, no match, hits: told apart by the coverage figures");
  if (!/Nothing is archived yet/.test(a2sv.stateLine(a2sv.searchState("x", { query: "x", results: [], coverage: a2cov(42, 0, 0) }))) || !/42 sessions could be/.test(a2sv.stateLine(a2sv.searchState("x", { query: "x", results: [], coverage: a2cov(42, 0, 0) })))) fail("nothing-archived line");
  else if (!/No match in 900 archived turns across 3 sessions/.test(a2sv.stateLine(a2sv.searchState("x", { query: "x", results: [], coverage: a2cov(42, 3, 900) })))) fail("no-match line");
  else if (!/1 match, best first/.test(a2sv.stateLine(a2sv.searchState("x", { query: "x", results: [a2hit], coverage: a2cov(42, 1, 5) })))) fail("hits line");
  else console.log("  ok  each state says its numbers, singular and plural right");
  if (!/no model involved/.test(a2sv.SEARCH_VS_ASK) || !/Ask/.test(a2sv.SEARCH_VS_ASK)) fail("search vs ask");
  else console.log("  ok  the page says what Search is and what Ask is");

  // #400 S9: the LLMs tab.
  const llv = await import(pathToFileURL(join(out, "lib/llmsView.js")));
  const llField = (path, type, value, required = false, choices) => ({ path, type, value, required, ...(choices ? { choices } : {}) });
  const llView = (o) => ({ catalog: "~/x/llms.toml", exists: true, error: null, sha256: "a".repeat(64), valid: true, fields: [], targets: [], compatibility: [], rule_version: 5, ...o });
  if (llv.llmsPhase(llView({ exists: false, error: "no LLM catalog" })).kind !== "absent") fail("llms absent");
  else if (llv.llmsPhase(llView({ error: "3 violations" })).kind !== "error") fail("llms error");
  else if (llv.llmsPhase(llView({})).kind !== "ready") fail("llms ready");
  else console.log("  ok  the LLMs tab tells no catalog, an unusable one and a ready one apart");
  if (llv.launchCommand("codex", "gpt-coder") !== "cct harness start codex --llm gpt-coder") fail("launch command");
  else console.log("  ok  the command to copy is the id-only cct harness start line");
  const llFields = [llField("providers.p.display_name", "string", "P"), llField("llms.m.model", "string", "m1", true),
    llField("llms.m.input", "array", ["text", "image"], false, ["text", "image"]), llField("bindings.b.max_output_tokens", "integer", 8000)];
  const llEntries = llv.entriesOf(llFields);
  if (llEntries.map((e) => e.entry).join(" ") !== "providers.p llms.m bindings.b" || llEntries[1].fields.length !== 2) fail("entriesOf");
  else console.log("  ok  the fields are grouped by their entry, in catalog order");
  const llEdits = llv.editsFrom(llFields, { "llms.m.model": "m2", "llms.m.input": "text,image", "bindings.b.max_output_tokens": "", "providers.p.display_name": " P " });
  if (JSON.stringify(llEdits) !== JSON.stringify([{ path: "llms.m.model", value: "m2" }, { path: "bindings.b.max_output_tokens", value: null }])) fail(`editsFrom: ${JSON.stringify(llEdits)}`);
  else if (llv.editsFrom(llFields, { "llms.m.model": "" }).length !== 0) fail("editsFrom required");
  else console.log("  ok  an edit is a changed field; emptying an optional one removes it; a required one is never emptied");
  if (llv.stateKind("supported") !== "valid" || llv.stateKind("incompatible") !== "invalid_evidence" || llv.stateKind("unavailable") !== "stale") fail("stateKind");
  else if (llv.editRefusal(409, "refusing to write through a symlink: llms.toml") !== "Nothing was written: refusing to write through a symlink: llms.toml"
           || !/Nothing was written: x/.test(llv.editRefusal(422, "x"))) fail("editRefusal");
  else console.log("  ok  launch states and refused saves read as what they are, a 409 in the command line's own words");
  const llSaved = llv.savedNote(2, [
    { target: "m", harness: "claude-code", changed: ["launch_identity", "options"] },
    { target: "m2", harness: "codex", changed: ["options"] },
  ]);
  if (llv.savedNote(1, []) !== "Saved 1 field.") fail("savedNote with nothing changed");
  else if (llSaved !== "Saved 2 fields. Test again before launching: m on claude-code, m2 on codex. Sessions started before this edit on m on claude-code will not resume.") fail(`savedNote: ${llSaved}`);
  else console.log("  ok  a save names each target it changed, to test again, and those that keep no resumable session");

  const a2fv = await import(pathToFileURL(join(out, "lib/filterView.js")));
  const a2fromUrl = a2fv.filtersFromParams((k) => ({ tool: "bash", min_cost: "0.5", max_cost: "abc", date_to: "2026-09-22", label: "" })[k] ?? null);
  const a2sorted = (o) => JSON.stringify(Object.fromEntries(Object.entries(o).sort()));
  if (a2sorted(a2fromUrl) !== a2sorted({ tool: "bash", min_cost: 0.5, date_to: "2026-09-22" })) fail(`filtersFromParams: ${JSON.stringify(a2fromUrl)}`);
  else if (a2fv.paramsFromFilters(a2fromUrl).toString() !== "date_to=2026-09-22&tool=bash&min_cost=0.5") fail(`paramsFromFilters: ${a2fv.paramsFromFilters(a2fromUrl)}`);
  else if (a2fv.activeCount(a2fromUrl) !== 3 || a2fv.activeCount({}) !== 0) fail("activeCount");
  else console.log("  ok  filters round-trip through the URL; a non-number and a blank are dropped; the active count is right");

  const a2sf = await import(pathToFileURL(join(out, "components/SessionFilters.js")));
  const a2facets = { developers: ["me"], models: ["m1", "m2"], tools: ["bash"], labels: ["rework_detected"] };
  const a2bar = render(a2sf.default, { filters: { tool: "bash", min_cost: 0.5 }, facets: a2facets, onChange: () => {} });
  if (!/<option value="m1">m1<\/option>/.test(a2bar) || !/<option value="rework_detected">/.test(a2bar)) fail("facet options");
  else if (!/clear 2 filters/.test(a2bar)) fail(`clear count: ${a2bar.match(/clear[^<]*/)?.[0]}`);
  else if (!/priced cost/.test(a2bar) || !/the whole day, inclusive/.test(a2bar)) fail("labels: priced cost / inclusive day");
  else console.log("  ok  the bar offers the facets, counts the active filters, and names priced cost and the inclusive day");
  const a2bare = render(a2sf.default, { filters: {}, facets: null, onChange: () => {} });
  if (/clear \d/.test(a2bare) || !/Any developer/.test(a2bare)) fail("bare bar");
  else console.log("  ok  no facets yet: the dropdowns still render with their any-value option, and there is nothing to clear");

  // ── feedback (#371 A3) ──────────────────────────────────────────────
  console.log("\nfeedback:");
  const a3fv = await import(pathToFileURL(join(out, "lib/feedbackView.js")));
  const a3vocab = [{ name: "rework_detected", type: "bool" }, { name: "rating", type: "num", min: 1, max: 5 }, { name: "note", type: "text" }];
  const a3row = (over) => ({ id: 1, session_id: 7, sequence_num: 3, tool_sequence_num: null, name: "note", value: "wrong file", rationale: null, source_type: "human", source_id: "gosha", supersedes: null, superseded_by: null, created_at: "2026-09-23T10:00:00Z", ...over });
  if (a3fv.targetKey(null, null) !== "session" || a3fv.targetKey(3, null) !== "turn:3" || a3fv.targetKey(3, 0) !== "call:3:0") fail("targetKey");
  else if (a3fv.targetLabel(null, null) !== "this session" || a3fv.targetLabel(3, 0) !== "turn #3, call 0") fail("targetLabel");
  else console.log("  ok  the three target levels key and label apart");
  if (a3fv.formatValue({ value: true }) !== "yes" || a3fv.formatValue({ value: false }) !== "no" || a3fv.formatValue({ value: 4 }) !== "4" || a3fv.formatValue({ value: "t" }) !== "t") fail("formatValue");
  else if (a3fv.sourceLabel(a3row()) !== "gosha" || a3fv.sourceLabel(a3row({ source_type: "judge", source_id: "heuristic-v1" })) !== "judge heuristic-v1") fail("sourceLabel");
  else console.log("  ok  values read as yes/no, numbers and text; a person by id, a judge by kind and name");
  const a3d = (t, raw, name) => a3fv.draftValue(t, raw, a3fv.typeFor(a3vocab, name));
  if (!("error" in a3d("bool", "", "rework_detected")) || a3d("bool", "true", "rework_detected").value !== true || a3d("bool", "false", "rework_detected").value !== false) fail("bool draft");
  else if (!("error" in a3d("num", "6", "rating")) || !("error" in a3d("num", "2.5", "rating")) || !("error" in a3d("num", "x", "rating")) || a3d("num", "4", "rating").value !== 4) fail("rating draft");
  else if (a3d("num", "0.75", "risk").value !== 0.75 || !("error" in a3d("text", "   ", "note")) || a3d("text", " ok ", "note").value !== "ok") fail("custom/text draft");
  else console.log("  ok  a draft is typed by its name: yes/no, an integer 1–5 for rating, any finite number for a custom name, non-blank text");
  const a3after = a3fv.applyWrite([a3row(), a3row({ id: 2, name: "rating", value: 3 })], a3row({ id: 9, supersedes: 1, value: "fixed" }));
  if (a3after.map((r) => r.id).join(",") !== "2,9") fail(`applyWrite: ${a3after.map((r) => r.id)}`);
  else console.log("  ok  a write that supersedes a row removes it from the current list and appends the new one");

  const a3fc = await import(pathToFileURL(join(out, "components/FeedbackControl.js")));
  const a3props = (over) => ({ sessionId: 7, sequenceNum: 3, rows: [], vocabulary: a3vocab, onChange: () => {}, ...over });
  const a3empty = render(a3fc.default, a3props({}));
  if (!/add feedback/.test(a3empty) || /replace/.test(a3empty)) fail(`empty: ${a3empty}`);
  else console.log("  ok  no rows: only the add affordance");
  const a3rows = render(a3fc.default, a3props({ rows: [a3row({ rationale: "it read app.py" }), a3row({ id: 2, name: "rework_detected", value: false, source_type: "judge", source_id: "heuristic-v1", supersedes: 1 })] }));
  if (!/wrong file/.test(a3rows) || !/it read app\.py/.test(a3rows) || !/gosha/.test(a3rows) || !/judge heuristic-v1/.test(a3rows) || !/replaced an earlier row/.test(a3rows)) fail(`rows: ${a3rows}`);
  else if ((a3rows.match(/>replace<\/button>/g) || []).length !== 2) fail("one replace per current row");
  else if (!/rework_detected<\/span><span[^>]*>no</.test(a3rows)) fail("a boolean row reads no");
  else console.log("  ok  current rows: name, value, rationale, who said it, a judge's row marked by kind, one replace each");
  const a3loading = render(a3fc.default, a3props({ vocabulary: null, rows: [a3row()] }));
  if (/add feedback/.test(a3loading) || /replace/.test(a3loading) || !/wrong file/.test(a3loading)) fail("vocabulary not loaded: rows shown, nothing to click");
  else console.log("  ok  before the vocabulary arrives the rows show and the form waits");
  const a3form = render(a3fc.FeedbackForm, { vocabulary: a3vocab, supersedes: null, target: "turn #3", onCancel: () => {}, onSubmit: async () => {} });
  if (!/feedback on turn #3/.test(a3form) || !/<option value="note" selected="">note<\/option>/.test(a3form) || !/custom name…/.test(a3form) || !/what you saw/.test(a3form)) fail(`form: ${a3form}`);
  else console.log("  ok  the form offers the vocabulary, defaults to the text name, and takes a custom name");
  const a3replace = render(a3fc.FeedbackForm, { vocabulary: a3vocab, supersedes: a3row({ name: "rating", value: 3 }), target: "this session", onCancel: () => {}, onSubmit: async () => {} });
  if (!/replace rating on this session/.test(a3replace) || /<select[^>]*aria-label="feedback name"/.test(a3replace) || !/placeholder="1–5"/.test(a3replace)) fail(`replace form: ${a3replace}`);
  else console.log("  ok  replacing keeps the name fixed and asks for a value of its type");

  // ── harness compare (#371 A4b) ──────────────────────────────────────
  console.log("\nharness compare:");
  const a4bRow = (over) => ({ kind: "value", value: "v1", is_group: false, sessions: 3, turns: 300, median_turns: 90, median_tool_calls: 12, errors: 6, errors_per_100_turns: 2, cost_usd: 1.5, priced_turns: 10, priceable_turns: 10, first_seen: null, last_seen: null, avg_interaction_quality: 4.25, rework_rate: 0.1, correction_rate: 0.2, sessions_judged: 2, labeled_turns: 40, expectations_met: 0, expectations_evaluated: 0, expectations_unknown: 0, expectations_unevaluated: 0, runs_with_expectations: 0, sessions_with_expectations: 0, expectation_rate: null, ...over });
  const a4bAgg = (rows, over) => ({ by: "cli_version", dimensions: ["instructions_digest", "cct_sha", "cct_version", "cli_version", "providers_digest"], rows, single_group: rows.filter((r) => !r.is_group).length <= 1, comparable_values: rows.filter((r) => !r.is_group).length, runs_spanning_groups: 0, runs_with_unmatched_sessions: 0, basis: "sessions grouped by the harness stamp", ...over });
  const a4bKind = (kind, value = null) => ({ kind, value });
  if (a4hv.dimensionLabel("cct_sha") !== "CCT commit" || a4hv.dimensionLabel("nope") !== "nope") fail("dimensionLabel");
  else if (a4hv.rowLabel(a4bKind("value", "a".repeat(64)), "cct_sha") !== "a".repeat(12)) fail("a digest row is shortened");
  else if (a4hv.rowLabel(a4bKind("mixed"), "cct_sha") !== "changed mid-session") fail("mixed label");
  else if (a4hv.rowLabel(a4bKind("absent"), "cct_sha") !== "no cct commit recorded") fail("absent label");
  else if (a4hv.rowLabel(a4bKind("unstamped"), "cct_sha") !== "no harness stamp") fail("unstamped label");
  else console.log("  ok  a value row shows a short digest; each named group reads as a sentence, not a value");
  if (a4hv.rowFilter(a4bKind("value", "2.1.5"), "cli_version") !== "cli_version:2.1.5") fail("value filter");
  else if (a4hv.rowFilter(a4bKind("absent"), "cct_sha") !== "absent:cct_sha") fail("absent filter carries its dimension");
  else if (a4hv.rowFilter(a4bKind("mixed"), "cct_sha") !== "mixed") fail("mixed filter");
  else if (a4hv.rowHref(a4bKind("absent"), "cct_sha") !== "/sessions?harness=absent%3Acct_sha") fail("href encoding");
  else console.log("  ok  every row — value, mixed, absent, unstamped — links to exactly its sessions");
  // A real cli_version may BE "mixed": it must stay a value row with its
  // own link and its own React key (A4b review P2).
  const a4bLiteral = a4bKind("value", "mixed");
  if (a4hv.rowLabel(a4bLiteral, "cli_version") !== "mixed") fail("a version spelled 'mixed' is shown as itself");
  else if (a4hv.rowFilter(a4bLiteral, "cli_version") !== "cli_version:mixed") fail("a version spelled 'mixed' links to its own sessions");
  else if (a4hv.rowKey(a4bLiteral) === a4hv.rowKey(a4bKind("mixed"))) fail("a value and a group that share a name must not share a React key");
  else console.log("  ok  a version string that spells a group name stays a value, with its own link and key");
  // The header badge uses the same precedence as the compare.
  if (a4hv.harnessState({ ...a4none, harness_mixed: true }) !== "mixed") fail("a mixed session with no facts must not read as unstamped");
  else console.log("  ok  mixed wins over unstamped on the header, as it does in the compare and the filter");
  if (a4hv.judged(null, 0) !== "—" || a4hv.judged(0.0, 0) !== "—" || a4hv.judged(0.0, 2) !== "0.00" || a4hv.judged(4.25, 2) !== "4.25") fail("judged");
  else console.log("  ok  no labels reads '—', never 0.00; a real zero still reads 0.00");
  const a4bState = (n) => a4hv.compareState(n === 0 ? [] : Array.from({ length: n }, (_, i) => a4bRow({ value: `v${i}` })), n);
  if (a4bState(0) !== "empty" || a4hv.compareState([a4bRow({ value: "mixed", is_group: true })], 0) !== "none-recorded" || a4bState(1) !== "single" || a4bState(2) !== "comparable") fail("compareState");
  else if (!/second one/.test(a4hv.stateLine("single", "cli_version")) || a4hv.stateLine("comparable", "cli_version") !== "") fail("stateLine");
  // The empty state must be true whether or not the hook is installed:
  // it explains that only sessions started after the install carry it,
  // rather than telling someone who has already installed it to install it.
  else if (!/after the stamp hook was installed/.test(a4hv.stateLine("none-recorded", "cct_sha")) || !/if you have not/.test(a4hv.stateLine("none-recorded", "cct_sha"))) fail("none-recorded wording");
  else console.log("  ok  empty, nothing-recorded, one version and a real comparison are told apart and explained");
  const a4bp = await import(pathToFileURL(join(out, "components/HarnessPanel.js")));
  const a4bTwo = render(a4bp.default, { data: a4bAgg([a4bRow({ value: "2.1.1" }), a4bRow({ value: "2.1.2" }), a4bRow({ kind: "mixed", value: null, is_group: true, sessions: 2, avg_interaction_quality: null, sessions_judged: 0, cost_usd: null })]) });
  if (!/2 comparable values/.test(a4bTwo) || !/4\.25/.test(a4bTwo)) fail("two versions compared");
  else if (!/changed mid-session/.test(a4bTwo) || !/harness=mixed/.test(a4bTwo)) fail("the mixed row is present and linked");
  else if (/>0\.00</.test(a4bTwo.split("changed mid-session")[1] ?? "")) fail("an unjudged group must not read 0.00");
  else console.log("  ok  two versions side by side, the mixed group named and linked, its unjudged figures blank");
  const a4bNone = render(a4bp.default, { data: a4bAgg([a4bRow({ kind: "absent", value: null, is_group: true })], { by: "cct_sha" }) });
  if (!/No session records CCT commit yet/.test(a4bNone) || !/after the stamp hook was installed/.test(a4bNone)) fail(`nothing recorded: ${a4bNone.slice(0, 300)}`);
  else console.log("  ok  a dimension nothing records yet says so and names the fix, instead of an empty table");
  const a4bOne = render(a4bp.default, { data: a4bAgg([a4bRow({ value: "2.1.1" })]) });
  if (!/A comparison needs a second one/.test(a4bOne)) fail("single version not explained");
  else console.log("  ok  one version explains that the figures are not a difference");
  const a4bPartial = render(a4bp.default, { data: a4bAgg([a4bRow({ value: "2.1.1", priced_turns: 3, priceable_turns: 10 })]) });
  if (!/\(partial\)/.test(a4bPartial) || !/3 of 10 priceable turns priced/.test(a4bPartial)) fail("partial pricing not disclosed");
  else console.log("  ok  a priced subtotal is marked partial with its coverage, never passed off as the total");

  // ── expectations on the compare (#371 A5) ───────────────────────────
  console.log("\nexpectations:");
  const a5cell = (over) => a4hv.expectationCell({ expectations_met: 4, expectations_evaluated: 4, expectations_unknown: 0, expectations_unevaluated: 0, runs_with_expectations: 1, sessions_with_expectations: 2, expectation_rate: 1, ...over });
  if (a5cell({}).primary !== "100%" || !/4\/4 evaluated/.test(a5cell({}).secondary)) fail(`cell: ${JSON.stringify(a5cell({}))}`);
  else if (a5cell({ expectations_met: 1, expectations_evaluated: 4, expectation_rate: 0.25 }).primary !== "25%") fail("percentage");
  else console.log("  ok  a judged row reads a success percentage with evaluation coverage beneath it");
  // The two ratios are DIFFERENT numbers and must not be confused: the
  // percentage is met/evaluated, the coverage is evaluated/carried.
  const a5distinct = a5cell({ expectations_met: 1, expectations_evaluated: 4, expectations_unknown: 2, expectations_unevaluated: 20, expectation_rate: 0.25 });
  if (a5distinct.primary !== "25%") fail(`success rate: ${a5distinct.primary}`);
  else if (!/4\/26 evaluated/.test(a5distinct.secondary)) fail(`coverage must be evaluated/carried: ${a5distinct.secondary}`);
  else if (/1\/4 evaluated/.test(a5distinct.secondary)) fail("coverage must not repeat the success ratio");
  else if (!/20 unevaluated/.test(a5distinct.secondary) || !/2 unknown/.test(a5distinct.secondary)) fail(`not-established parts: ${a5distinct.secondary}`);
  else console.log("  ok  with a not-met case the two ratios differ: 25% met of the evaluated, 4 of 26 evaluated at all");
  // 100% must mean COMPLETE success, so a rate just under 1 never rounds up.
  if (a4hv.successPercent(999 / 1000) === "100%") fail("999/1000 must not read 100%");
  else if (a4hv.successPercent(999 / 1000) !== "99%") fail(`near-complete: ${a4hv.successPercent(999 / 1000)}`);
  else if (a4hv.successPercent(1) !== "100%" || a4hv.successPercent(0) !== "0%") fail("exact bounds");
  else console.log("  ok  100% only when every evaluated expectation was met; 999/1000 reads 99%");
  const a5none = a5cell({ runs_with_expectations: 0, expectations_evaluated: 0, expectation_rate: null, expectations_met: 0 });
  if (a5none.primary !== "—" || !/no runs/.test(a5none.secondary)) fail(`no runs: ${JSON.stringify(a5none)}`);
  else console.log("  ok  a row with no attributed run reads '—', never 0%");
  const a5unevaluated = a5cell({ expectations_met: 0, expectations_evaluated: 0, expectations_unevaluated: 22, expectation_rate: null });
  if (a5unevaluated.primary !== "—") fail("unevaluated must not read 0%");
  else if (!/0\/22 evaluated/.test(a5unevaluated.secondary) || !/22 unevaluated/.test(a5unevaluated.secondary)) fail(`unevaluated not shown: ${a5unevaluated.secondary}`);
  else console.log("  ok  nothing evaluated reads '—' and says how much was not established");
  const a5mixed = a5cell({ expectations_met: 1, expectations_evaluated: 1, expectations_unknown: 1, expectations_unevaluated: 22, expectation_rate: 1 });
  if (!/1\/24 evaluated/.test(a5mixed.secondary) || !/22 unevaluated/.test(a5mixed.secondary) || !/1 unknown/.test(a5mixed.secondary)) fail(`mixed secondary: ${a5mixed.secondary}`);
  else if (!/in neither side/.test(a5mixed.title) || !/1 run/.test(a5mixed.title) || !/2 sessions/.test(a5mixed.title)) fail(`tooltip: ${a5mixed.title}`);
  else console.log("  ok  unknown and unevaluated ride beside the rate, and the tooltip says they are in neither side of it");
  if (a4hv.exclusionNote(0, 0) !== null) fail("no exclusions must render no note");
  else if (!/spanned more than one harness version/.test(a4hv.exclusionNote(2, 0))) fail("spanning note");
  else if (!/never ingested/.test(a4hv.exclusionNote(0, 3)) || !/noise population/.test(a4hv.exclusionNote(0, 3)) || !/recorded none/.test(a4hv.exclusionNote(0, 3))) fail(`unmatched note must cover all three causes: ${a4hv.exclusionNote(0, 3)}`);
  else console.log("  ok  the exclusion note appears only when runs were excluded, and names every cause");
  const a5panel = render(a4bp.default, { data: a4bAgg([a4bRow({ value: "2.1.1", expectations_met: 4, expectations_evaluated: 4, expectations_unevaluated: 22, runs_with_expectations: 6, sessions_with_expectations: 6, expectation_rate: 1 })], { runs_spanning_groups: 1, runs_with_unmatched_sessions: 2 }) });
  if (!/<th[^>]*>Expectations<\/th>/.test(a5panel)) fail("the Expectations column is missing");
  else if (!/100%/.test(a5panel) || !/4\/26 evaluated/.test(a5panel) || !/22 unevaluated/.test(a5panel)) fail("cell contents");
  else if (!/Not counted in any row/.test(a5panel) || !/1 run spanned/.test(a5panel) || !/2 runs could not be placed/.test(a5panel)) fail("the exclusion note is missing from the panel");
  else console.log("  ok  one Expectations column in the table, with the excluded runs named in a note below it");

  // ── #371 A6: session lineage ────────────────────────────────────────
  // Six mutually exclusive states. The first assertion is that no
  // state's distinguishing marker appears in another state's render:
  // without it, "no ancestor" and "not assessed yet" could share a
  // sentence and the panel would conflate an absence with a question
  // nobody asked.
  console.log("\nlineage panel:");
  const a6lv = await import(pathToFileURL(join(out, "lib/lineageView.js")));
  const a6panel = await import(pathToFileURL(join(out, "components/LineagePanel.js")));
  const a6render = (view) =>
    renderToStaticMarkup(React.createElement(a6panel.default, { view }));
  const a6member = (o = {}) => ({
    member_ref: 1, source_key: "/p/one.jsonl", native_session_id: "s",
    session_ref: 1, source_available: true, turn_uuid_count: 10,
    is_root: true, is_terminal: false, join_suspected: false, children: [], ...o,
  });
  const a6view = (o = {}) => ({
    session_ref: 1, copilot: "claude-code", lineage_support: "native",
    assessment: "complete", no_ancestor_found: false, ambiguous: false,
    thread_refs: [], sources_known: 1, sources_assessed: 1,
    sources_available: 1, sources_unavailable: 0, relation_candidates: [],
    thread: null, ...o,
  });
  const a6thread = (o = {}) => ({
    thread_id: "abc", fork_suspected: false, terminal_ambiguous: false,
    root_ambiguous: false, member_count: 2,
    roots: [a6member({ children: [a6member({ member_ref: 2, source_key: "/p/two.jsonl", is_root: false, is_terminal: true })] })],
    edges: [{ ancestor: 1, descendant: 2, provenance: "uuid_containment", shared_uuids: 100, ancestor_containment: 1, descendant_containment: 0.7, ancestor_only: 0, descendant_only: 40, rule_version: "containment-net-growth-v1" }],
    joins: [], ...o,
  });
  const A6_STATES = [
    ["unsupported", a6view({ copilot: "aider", lineage_support: "unsupported" }), /no per-turn identifier/],
    ["unassessed", a6view({ assessment: "unassessed", sources_known: 2, sources_assessed: 0 }), /No completed lineage assessment is stored/],
    ["incomplete", a6view({ assessment: "incomplete", sources_unavailable: 1 }), /could not be read/],
    ["no-ancestor", a6view({ no_ancestor_found: true }), /No ancestor found/],
    ["ambiguous", a6view({ ambiguous: true, thread_refs: [1, 2] }), /separate threads/],
    ["thread", a6view({ thread_refs: [1], thread: a6thread() }), /Resumed lineage across/],
  ];
  const a6rendered = new Map();
  for (const [name, view, marker] of A6_STATES) {
    const html = a6render(view);
    a6rendered.set(name, html);
    if (!marker.test(html)) fail(`A6 state ${name}: its own marker is missing`);
    if (a6lv.lineageState(view) !== name) fail(`A6 lineageState(${name}) disagrees with the panel`);
  }
  for (const [name, , marker] of A6_STATES) {
    for (const [other, html] of a6rendered) {
      if (other !== name && marker.test(html)) {
        fail(`A6 marker for ${name} also appears in ${other} — the states are not distinguishable`);
      }
    }
  }
  if (process.exitCode) { /* reported above */ }
  else console.log("  ok  six lineage states, each with a marker that appears in no other");

  // The tree must never render as a sequence.
  const forked = a6view({ thread_refs: [1], thread: a6thread({
    fork_suspected: true, member_count: 3,
    roots: [a6member({ children: [
      a6member({ member_ref: 2, source_key: "/p/left.jsonl", is_root: false, is_terminal: true }),
      a6member({ member_ref: 3, source_key: "/p/right.jsonl", is_root: false, is_terminal: true }),
    ] })],
  }) });
  const forkHtml = a6render(forked);
  for (const [name, html] of a6rendered) {
    if (/<ol[\s>]/.test(html)) fail(`A6 ${name}: an <ol> announces a SEQUENCE, which the lineage is not`);
  }
  if (!/role="tree"/.test(a6rendered.get("thread")) || !/aria-level="1"/.test(a6rendered.get("thread"))) {
    fail("the lineage must be a tree with explicit levels, not a list");
  } else console.log("  ok  the lineage is a tree with levels, and no ordered list anywhere");

  const termHtml = a6render(a6view({ thread_refs: [1], thread: a6thread({ terminal_ambiguous: true }) }));
  if (!/none was chosen as the latest/.test(termHtml)) fail("terminal ambiguity is silent in the panel");
  else console.log("  ok  multiple live continuations are named, and none is chosen");

  const depths = [...forkHtml.matchAll(/data-depth="(\d+)"/g)].map((m) => m[1]);
  if (/<ol[\s>]/.test(forkHtml)) fail("the forked tree must not be an ordered list");
  else if (depths.join(",") !== "0,1,1") fail(`a fork must render two SIBLINGS at one depth, got ${depths}`);
  else if (!/nothing orders them/.test(forkHtml)) fail("the fork note is missing");
  else console.log("  ok  a fork renders as siblings at equal depth, with nothing ordering them");

  // A direction-ambiguous candidate must not read as a merge proposal.
  const candHtml = a6render(a6view({
    relation_candidates: [{ member_a: 1, member_b: 2, shared_uuids: 9, a_only: 3, b_only: 3, candidate_kind: "direction_ambiguous", rule_version: "containment-net-growth-v1" }],
  }));
  if (!/not a suggestion to merge/.test(candHtml)) fail("a direction-ambiguous candidate must say it is not a merge proposal");
  else console.log("  ok  a direction-ambiguous candidate is not presented as a merge");


  if (!process.exitCode) console.log("\nstates-check: all states asserted");
} finally {
  rmSync(out, { recursive: true, force: true });
}
