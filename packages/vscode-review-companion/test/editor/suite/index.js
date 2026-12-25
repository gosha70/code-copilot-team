"use strict";

// The suite the test instance runs (plan.md, "The in-editor checks"). It
// starts a stand-in server on a loopback port chosen at run time, points the
// two settings at it, drives the six commands and writes one result per
// check to the file the launcher reads.

const fs = require("fs");
const path = require("path");
const http = require("http");
const vscode = require("vscode");

const ENV_SUITE_CONFIG = "CCT_REVIEW_SUITE_CONFIG";
const SECTION = "cctReview";
const VIEW_TYPE = "cctReview.page";
const SCHEME = "cct-review";
const ENFORCEMENT_LINE =
  "Shows what the auto-build driver recorded. It enforces nothing and decides nothing: gates, caps and decisions are the driver's.";
const EVIDENCE_ID = "ledger--phase-3--test-2.log";
const FAILING_LINE = "FAILED tests/test_cli.py::test_cli_prints_greeting";
const PING_PATH = "/page-script-ran";
const COMMANDS = {
  page: "cctReview.openReviewPage",
  spec: "cctReview.openSpec",
  evidence: "cctReview.openEvidence",
  changed: "cctReview.openChangedFile",
  waits: "cctReview.showWaitsFor",
  place: "cctReview.placeCommand",
};
const POLL_MS = 200;
const WAIT_MS = 20000;
const NOT_RUN_WAIT_MS = 4000;

/** @param {number} ms */
function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/**
 * @param {() => boolean | Promise<boolean>} condition
 * @param {number} [ms]
 */
async function waitFor(condition, ms = WAIT_MS) {
  const deadline = Date.now() + ms;
  while (Date.now() < deadline) {
    if (await condition()) {
      return true;
    }
    await sleep(POLL_MS);
  }
  return condition();
}

/** @param {string} file */
function real(file) {
  return fs.realpathSync(file);
}

/** @param {boolean} condition @param {string} detail */
function expect(condition, detail) {
  if (!condition) {
    throw new Error(detail);
  }
}

/** A stand-in for the API and the Studio. */
function standIn() {
  /** @type {{ method: string, url: string }[]} */
  const seen = [];
  const state = { record: /** @type {any} */ (null), notFound: false };
  const server = http.createServer((req, res) => {
    seen.push({ method: req.method || "", url: req.url || "" });
    const key = state.record ? state.record.key : "";
    if (req.url === `/api/runs/${key}/review`) {
      if (state.notFound) {
        res.writeHead(404, { "content-type": "application/json" });
        res.end('{"detail":"not found"}');
        return;
      }
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify(state.record));
      return;
    }
    if (req.url === `/runs/${key}`) {
      res.writeHead(200, { "content-type": "text/html" });
      res.end(
        `<!DOCTYPE html><html><body><p>stand-in review page</p><script>fetch('${PING_PATH}').catch(function(){});</script></body></html>`,
      );
      return;
    }
    if (req.url === PING_PATH) {
      res.writeHead(204);
      res.end();
      return;
    }
    res.writeHead(404);
    res.end();
  });
  return {
    seen,
    state,
    /** @returns {Promise<string>} */
    start: () =>
      new Promise((resolve) => {
        server.listen(0, "127.0.0.1", () => {
          const address = /** @type {import('net').AddressInfo} */ (
            server.address()
          );
          resolve(`http://127.0.0.1:${address.port}`);
        });
      }),
    /** @returns {Promise<void>} */
    stop: () =>
      new Promise((resolve) => {
        server.closeAllConnections();
        server.close(() => resolve());
      }),
  };
}

function webviewTabs() {
  return vscode.window.tabGroups.all
    .flatMap((group) => group.tabs)
    .filter(
      (tab) =>
        tab.input instanceof vscode.TabInputWebview &&
        tab.input.viewType.endsWith(VIEW_TYPE),
    );
}

/** @param {string} id @param {any[]} args */
function run(id, ...args) {
  return /** @type {Promise<any>} */ (
    Promise.resolve(vscode.commands.executeCommand(id, ...args))
  );
}

async function closeTerminals() {
  for (const terminal of [...vscode.window.terminals]) {
    terminal.dispose();
  }
  await waitFor(() => vscode.window.terminals.length === 0, 5000);
}

/**
 * A person's own terminal, active, in another folder. It runs no shell: what
 * is typed into it goes, once a line end arrives, to the file it returns.
 * @param {string} dir
 */
async function activeTerminalElsewhere(dir) {
  fs.mkdirSync(dir);
  const received = path.join(dir, "received");
  const terminal = vscode.window.createTerminal({
    name: "elsewhere",
    cwd: vscode.Uri.file(dir),
    shellPath: "/bin/sh",
    shellArgs: ["-c", "exec cat > received"],
  });
  terminal.show();
  expect(
    await waitFor(
      () =>
        fs.existsSync(received) && vscode.window.activeTerminal === terminal,
    ),
    "the other terminal did not start or is not the active one",
  );
  return { terminal, received };
}

/**
 * Only the stand-in server can say that the page's script ran.
 * @param {boolean} live
 */
function pageCheckName(live) {
  return live
    ? "Open Review Page opens a tab of the extension (whether the page script ran is not checked in live mode)"
    : "Open Review Page opens a tab of the extension, and the page script ran";
}

async function runSuite() {
  const config = JSON.parse(
    fs.readFileSync(
      /** @type {string} */ (process.env[ENV_SUITE_CONFIG]),
      "utf8",
    ),
  );
  const sample = JSON.parse(fs.readFileSync(config.sampleRecord, "utf8"));
  const feature = sample.feature_id;
  const resume = `scripts/auto-build-loop.sh ${feature} --resume`;
  /** @type {{ n: number, name: string, ok: boolean, detail?: string }[]} */
  const checks = [];
  /** @type {string[]} */
  const leftOut = [];
  const live = config.live;

  /** @param {number} n @param {string} name @param {() => Promise<void>} body */
  async function check(n, name, body) {
    if (live && n > 5) {
      leftOut.push(`${n}. ${name}`);
      return;
    }
    try {
      await body();
      checks.push({ n, name, ok: true });
    } catch (error) {
      checks.push({
        n,
        name,
        ok: false,
        detail: error instanceof Error ? error.message : String(error),
      });
    }
  }

  const server = standIn();
  server.state.record = sample;
  const base = live ? null : await server.start();
  const settings = vscode.workspace.getConfiguration(SECTION);
  await settings.update(
    "apiUrl",
    live ? live.api : base,
    vscode.ConfigurationTarget.Global,
  );
  await settings.update(
    "studioUrl",
    live ? live.studio : base,
    vscode.ConfigurationTarget.Global,
  );

  await check(
    1,
    "the extension is the installed copy and its six commands exist",
    async () => {
      const extension = vscode.extensions.getExtension(config.extensionId);
      expect(!!extension, `extension ${config.extensionId} not found`);
      const ext = /** @type {vscode.Extension<any>} */ (extension);
      expect(
        real(ext.extensionPath).startsWith(real(config.extensionsDir)),
        `loaded from ${ext.extensionPath}, not the throwaway extensions directory`,
      );
      await ext.activate();
      const all = await vscode.commands.getCommands(true);
      const missing = Object.values(COMMANDS).filter((c) => !all.includes(c));
      expect(
        missing.length === 0,
        `commands not registered: ${missing.join(", ")}`,
      );
    },
  );

  const specPath = real(
    path.join(config.workspace, "specs", feature, "spec.md"),
  );
  await check(2, "Open Spec opens the sample spec.md", async () => {
    const result = await run(COMMANDS.spec);
    expect(result && result.ok, `result ${JSON.stringify(result)}`);
    const active = vscode.window.activeTextEditor;
    expect(
      !!active && real(active.document.uri.fsPath) === specPath,
      `active editor is ${active ? active.document.uri.fsPath : "none"}`,
    );
  });

  await check(
    3,
    pageCheckName(!!live),
    async () => {
      const result = await run(COMMANDS.page);
      expect(result && result.ok, `result ${JSON.stringify(result)}`);
      expect(
        await waitFor(() => webviewTabs().length === 1),
        `page tabs open: ${webviewTabs().length}`,
      );
      if (!live) {
        const sawPage = await waitFor(() =>
          server.seen.some((r) => r.url === `/runs/${sample.key}`),
        );
        const sawScript = await waitFor(() =>
          server.seen.some((r) => r.url === PING_PATH),
        );
        expect(sawPage, "the stand-in saw no page request");
        expect(
          sawScript,
          "the stand-in saw the page request but not the page script's call",
        );
      }
    },
  );

  await check(4, "Open Evidence File opens the failing test log", async () => {
    const result = await run(COMMANDS.evidence, EVIDENCE_ID);
    expect(result && result.ok, `result ${JSON.stringify(result)}`);
    const expected = real(
      path.join(
        config.workspace,
        ".cct",
        "auto-build",
        feature,
        "phase-3",
        "test-2.log",
      ),
    );
    const active = vscode.window.activeTextEditor;
    expect(
      !!active && real(active.document.uri.fsPath) === expected,
      `active editor is ${active ? active.document.uri.fsPath : "none"}`,
    );
    expect(
      /** @type {vscode.TextEditor} */ (active).document
        .getText()
        .includes(FAILING_LINE),
      "the log has no failing test line",
    );
  });

  await check(
    5,
    "Show What the Run Waits For shows the recorded reason and actions, read-only",
    async () => {
      const result = await run(COMMANDS.waits);
      expect(result && result.ok, `result ${JSON.stringify(result)}`);
      const active = vscode.window.activeTextEditor;
      expect(
        !!active && active.document.uri.scheme === SCHEME,
        `active document is ${active ? active.document.uri.toString() : "none"}`,
      );
      const document = /** @type {vscode.TextEditor} */ (active).document;
      const text = document.getText();
      expect(
        text.split("\n")[0] === ENFORCEMENT_LINE,
        "the first line is not the FR-12 line",
      );
      expect(text.includes("test_failure"), "no test_failure");
      for (const action of sample.decision.escalations[0].human_actions) {
        expect(text.includes(action), `action not word for word: ${action}`);
      }
      // What a person can do: typing into the editor changes nothing.
      await vscode.commands.executeCommand("type", { text: "x" });
      await sleep(POLL_MS);
      expect(
        document.getText() === text && !document.isDirty,
        "typing into the document changed it",
      );
    },
  );

  await check(
    6,
    "Put a Run Command in the Terminal: the sample's record carries none",
    async () => {
      const result = await run(COMMANDS.place);
      expect(
        result && !result.ok && result.reason === "nothing_to_place",
        `result ${JSON.stringify(result)}`,
      );
    },
  );

  await check(
    7,
    "with a terminal active in another folder, the resume command is placed in the extension's own, in the run's folder, and was not run; the same text with a line end was (control)",
    async () => {
      await closeTerminals();
      const elsewhere = await activeTerminalElsewhere(
        path.join(path.dirname(config.mark), "elsewhere"),
      );
      server.state.record = {
        ...sample,
        decision: {
          ...sample.decision,
          kind: "milestone",
          reason: "milestone_pause",
          escalations: [],
          signoff: {
            line: "approved-by: <name> <date>",
            file: `specs/${feature}/automation-summary.md`,
          },
          resume_command: resume,
        },
      };
      const result = await run(COMMANDS.place, resume);
      expect(
        result && result.ok && result.placed === resume,
        `result ${JSON.stringify(result)}`,
      );
      const terminal = /** @type {vscode.Terminal} */ (
        vscode.window.terminals.find((t) => t.name === result.terminal)
      );
      expect(!!terminal, `no terminal named ${result.terminal}`);
      expect(
        terminal !== elsewhere.terminal,
        "the command was placed in the person's own terminal",
      );
      const shellPid = await terminal.processId;
      expect(typeof shellPid === "number", "the terminal has no shell process");
      await sleep(NOT_RUN_WAIT_MS);
      expect(
        !fs.existsSync(config.mark),
        "the placed command ran: the mark file exists",
      );
      const control = vscode.window.createTerminal({
        name: "control",
        cwd: vscode.Uri.file(config.workspace),
      });
      control.sendText(resume, true);
      expect(
        await waitFor(() => fs.existsSync(config.mark)),
        "the control did not run: no mark file",
      );
      const lines = fs.readFileSync(config.mark, "utf8").trim().split("\n");
      expect(lines.length === 1, `the mark file has ${lines.length} lines`);
      // The person's Enter in each terminal: the placed text runs from the
      // extension's own, so it is there and its relative path resolves; the
      // other terminal held nothing but this line end.
      terminal.sendText("", true);
      expect(
        await waitFor(
          () =>
            fs.readFileSync(config.mark, "utf8").trim().split("\n").length === 2,
        ),
        "Enter in the extension's terminal did not run the placed command",
      );
      elsewhere.terminal.sendText("", true);
      expect(
        await waitFor(() => fs.statSync(elsewhere.received).size > 0),
        "the other terminal did not record its line end",
      );
      const received = fs.readFileSync(elsewhere.received, "utf8");
      expect(
        received.trim() === "",
        `the other terminal received ${JSON.stringify(received)}`,
      );
    },
  );

  await check(
    8,
    "a review-breaker record offers the three /review-decide texts, and one is placed",
    async () => {
      await closeTerminals();
      server.state.record = {
        ...sample,
        decision: {
          ...sample.decision,
          reason: "review_breaker",
          escalations: [
            {
              ...sample.decision.escalations[0],
              reason: "review_breaker",
              review_decide: {
                command: "/review-decide",
                choices: ["approve", "reject", "retry"],
              },
            },
          ],
        },
      };
      const result = await run(COMMANDS.place, "/review-decide retry");
      const offered =
        result && Array.isArray(result.offered) ? result.offered : [];
      const want = [
        "/review-decide approve",
        "/review-decide reject",
        "/review-decide retry",
      ];
      expect(
        want.every((t) => offered.includes(t)) && offered.length === 3,
        `offered ${JSON.stringify(offered)}`,
      );
      expect(
        result.ok && result.placed === "/review-decide retry",
        `result ${JSON.stringify(result)}`,
      );
      expect(
        vscode.window.terminals.some((t) => t.name === result.terminal),
        "no terminal with the placed text",
      );
    },
  );

  await check(
    9,
    'a resume command carrying "; touch x" is not offered',
    async () => {
      const hostile = `${resume}; touch x`;
      server.state.record = {
        ...sample,
        decision: {
          ...sample.decision,
          kind: "milestone",
          escalations: [],
          resume_command: hostile,
        },
      };
      const result = await run(COMMANDS.place, hostile);
      expect(
        result && !result.ok && result.reason === "nothing_to_place",
        `result ${JSON.stringify(result)}`,
      );
      expect(
        Array.isArray(result.offered) && result.offered.length === 0,
        `offered ${JSON.stringify(result.offered)}`,
      );
    },
  );

  await check(
    10,
    "the API answering 404: run_not_served, and no new tab",
    async () => {
      server.state.record = sample;
      server.state.notFound = true;
      const before = webviewTabs().length;
      const result = await run(COMMANDS.page);
      expect(
        result && !result.ok && result.reason === "run_not_served",
        `result ${JSON.stringify(result)}`,
      );
      expect(webviewTabs().length === before, "a tab was opened");
      server.state.notFound = false;
    },
  );

  await check(
    11,
    "Open Changed File opens a file of the record's list, and says why a deleted, gone, outside or binary one, or a record without a list, cannot be",
    async () => {
      const outside = path.join(path.dirname(config.mark), "outside.txt");
      fs.writeFileSync(outside, "outside");
      fs.symlinkSync(outside, path.join(config.workspace, "link.txt"));
      fs.writeFileSync(
        path.join(config.workspace, "logo.png"),
        Buffer.from([0x89, 0x50, 0x4e, 0x47, 0, 0, 0, 0, 0xff, 0]),
      );
      const plan = `specs/${feature}/plan.md`;
      const [first, second, third] = sample.phases;
      server.state.record = {
        ...sample,
        phases: [
          {
            ...first,
            changed_files: [
              { status: "A", path: plan, spec: true },
              { status: "D", path: "src/old.py", spec: false },
              { status: "M", path: "src/gone.py", spec: false },
            ],
            changed_files_reason: null,
          },
          {
            ...second,
            changed_files: [
              { status: "M", path: "../outside.txt", spec: false },
              { status: "A", path: "link.txt", spec: false },
              { status: "A", path: "logo.png", spec: false },
            ],
            changed_files_reason: null,
          },
          third,
        ],
      };
      const result = await run(COMMANDS.changed, plan);
      expect(result && result.ok, `result ${JSON.stringify(result)}`);
      const planPath = real(path.join(config.workspace, plan));
      const activePath = () => {
        const active = vscode.window.activeTextEditor;
        return active ? active.document.uri.fsPath : "none";
      };
      expect(
        activePath() !== "none" && real(activePath()) === planPath,
        `active editor is ${activePath()}`,
      );
      for (const [file, reason] of [
        ["src/old.py", "file_missing"],
        ["src/gone.py", "file_missing"],
        ["../outside.txt", "path_refused"],
        ["link.txt", "path_refused"],
        ["logo.png", "file_not_text"],
      ]) {
        const refused = await run(COMMANDS.changed, file);
        expect(
          refused && !refused.ok && refused.reason === reason,
          `${file}: result ${JSON.stringify(refused)}`,
        );
        expect(
          real(activePath()) === planPath,
          `${file}: the active editor became ${activePath()}`,
        );
      }
      server.state.record = sample;
      const none = await run(COMMANDS.changed);
      expect(
        none &&
          none.reason === "no_changed_files" &&
          none.why.some((/** @type {string} */ w) =>
            w.includes(first.changed_files_reason),
          ),
        `the sample's own record: result ${JSON.stringify(none)}`,
      );
    },
  );

  await check(
    12,
    "the API stopped: api_unreachable for the page, the evidence, the changed files, the document and the terminal; Open Spec still works",
    async () => {
      await server.stop();
      for (const [name, id, args] of [
        ["page", COMMANDS.page, []],
        ["evidence", COMMANDS.evidence, [EVIDENCE_ID]],
        ["changed files", COMMANDS.changed, []],
        ["document", COMMANDS.waits, []],
        ["terminal", COMMANDS.place, [resume]],
      ]) {
        const result = await run(
          /** @type {string} */ (id),
          .../** @type {any[]} */ (args),
        );
        expect(
          result && !result.ok && result.reason === "api_unreachable",
          `${name}: result ${JSON.stringify(result)}`,
        );
      }
      const spec = await run(COMMANDS.spec);
      expect(spec && spec.ok, `spec: result ${JSON.stringify(spec)}`);
    },
  );

  await closeTerminals();
  fs.writeFileSync(
    config.resultsFile,
    JSON.stringify({ version: vscode.version, checks, leftOut }),
  );
  return checks.every((c) => c.ok);
}

async function runAndReport() {
  const ok = await runSuite();
  if (!ok) {
    throw new Error("in-editor checks failed");
  }
}

module.exports = { run: runAndReport, pageCheckName };
