"use strict";

// FR-14: run the packaged extension inside a real VS Code, isolated in one
// fresh temporary directory, and end it by its own process id.
//
// Read plan.md, "The proof run", items 5 to 7, before changing this file:
// VSCODE_PORTABLE keeps argv.json out of ~/.vscode, the data path is kept
// short (socket path limit), and HOME is not changed.

const fs = require("fs");
const os = require("os");
const path = require("path");
const crypto = require("crypto");
const { spawn, spawnSync } = require("child_process");
const { checkLoopbackUrl } = require("../../src/api");

const PACKAGE_DIR = path.resolve(__dirname, "..", "..");
const MANIFEST = JSON.parse(
  fs.readFileSync(path.join(PACKAGE_DIR, "package.json"), "utf8"),
);
const EXTENSION_ID = `${MANIFEST.publisher}.${MANIFEST.name}`.toLowerCase();
const VSIX = path.join(PACKAGE_DIR, `${MANIFEST.name}.vsix`);
const FIXTURE_DIR = path.resolve(
  PACKAGE_DIR,
  "..",
  "..",
  "scripts",
  "session_analytics",
  "tests",
  "fixtures",
  "review_view",
);
const SAMPLE_PROJECT = path.join(FIXTURE_DIR, "project");
const SAMPLE_RECORD = path.join(FIXTURE_DIR, "expected-review.json");
const SUITE = path.join(__dirname, "suite", "index.js");

const MAC_EDITOR = "/Applications/Visual Studio Code.app/Contents/MacOS/Code";
const ENV_BIN = "CCT_VSCODE_BIN";
const ENV_REQUIRED = "CCT_VSCODE_REQUIRED";
const ENV_KEEP = "CCT_VSCODE_KEEP";
const ENV_LIVE_API = "CCT_REVIEW_LIVE_API_URL";
const ENV_LIVE_STUDIO = "CCT_REVIEW_LIVE_STUDIO_URL";
const ENV_SUITE_CONFIG = "CCT_REVIEW_SUITE_CONFIG";
const SKIPPED_LINE = "SKIPPED: in-editor test not run: no VS Code found";

const TIME_LIMIT_MS = 120 * 1000;
const KILL_GRACE_MS = 5 * 1000;
const INSTALL_TIMEOUT_MS = 60 * 1000;
const LEFTOVER_WAIT_MS = 15 * 1000;
const SOCKET_PATH_LIMIT = 103;
const SOCKET_NAME_ALLOWANCE = 24;
const TMP_PREFIX = "cv-";

const USER_VSCODE = path.join(os.homedir(), ".vscode");
const USER_ARGV = path.join(USER_VSCODE, "argv.json");
const USER_EXTENSIONS = path.join(USER_VSCODE, "extensions");

/** @param {string} text */
function say(text) {
  process.stdout.write(`${text}\n`);
}

/** @param {string} file */
function digest(file) {
  try {
    return crypto
      .createHash("sha256")
      .update(fs.readFileSync(file))
      .digest("hex");
  } catch {
    return "absent";
  }
}

function ownExtensionEntries() {
  try {
    return fs
      .readdirSync(USER_EXTENSIONS)
      .filter(
        (name) =>
          name.toLowerCase().startsWith(`${EXTENSION_ID}-`) ||
          name.toLowerCase() === EXTENSION_ID,
      )
      .sort();
  } catch {
    return [];
  }
}

/** @param {string} file */
function isExecutable(file) {
  try {
    fs.accessSync(file, fs.constants.X_OK);
    return fs.statSync(file).isFile();
  } catch {
    return false;
  }
}

/** FR-14.1: the editor named by CCT_VSCODE_BIN, and then only it; else the macOS path. */
function findEditor() {
  const named = process.env[ENV_BIN];
  if (named !== undefined && named !== "") {
    return isExecutable(named) ? named : null;
  }
  return isExecutable(MAC_EDITOR) ? MAC_EDITOR : null;
}

/** The editor's own command-line tool, next to its executable (macOS layout). */
/** @param {string} editor */
function cliScript(editor) {
  return path.resolve(
    path.dirname(editor),
    "..",
    "Resources",
    "app",
    "out",
    "cli.js",
  );
}

/** An environment without the calling editor's or Electron's variables. */
/** @param {string} portable */
function cleanEnv(portable) {
  /** @type {Record<string, string>} */
  const env = {};
  for (const [k, v] of Object.entries(process.env)) {
    if (
      v === undefined ||
      k.startsWith("VSCODE_") ||
      k.startsWith("ELECTRON_") ||
      k === "NODE_OPTIONS"
    ) {
      continue;
    }
    env[k] = v;
  }
  env.VSCODE_PORTABLE = portable;
  return env;
}

/** @param {number} pid */
function alive(pid) {
  try {
    process.kill(pid, 0);
    return true;
  } catch {
    return false;
  }
}

/** @param {number} ms */
function sleep(ms) {
  return new Promise((resolve) => setTimeout(resolve, ms));
}

/** Processes whose command line names the temporary directory: what the run left. */
/** @param {string} tmp */
function processesUsing(tmp) {
  const listed = spawnSync("ps", ["-ax", "-o", "pid=,command="], {
    encoding: "utf8",
  });
  if (listed.status !== 0) {
    return [];
  }
  const own = new Set([String(process.pid), String(listed.pid)]);
  return listed.stdout
    .split("\n")
    .filter((line) => line.includes(tmp))
    .map((line) => line.trim().split(/\s+/)[0])
    .filter((pid) => !own.has(pid));
}

/** The throwaway profile: workspace trust off (the extension is off in Restricted Mode), /bin/sh terminals, no updates. */
/** @param {string} userData */
function writeProfile(userData) {
  const settings = {
    "security.workspace.trust.enabled": false,
    "telemetry.telemetryLevel": "off",
    "update.mode": "none",
    "extensions.autoUpdate": false,
    "extensions.autoCheckUpdates": false,
    "workbench.startupEditor": "none",
    "workbench.enableExperiments": false,
    "window.restoreWindows": "none",
    "git.enabled": false,
    "terminal.integrated.defaultProfile.osx": "cct-sh",
    "terminal.integrated.defaultProfile.linux": "cct-sh",
    "terminal.integrated.profiles.osx": { "cct-sh": { path: "/bin/sh" } },
    "terminal.integrated.profiles.linux": { "cct-sh": { path: "/bin/sh" } },
    "terminal.integrated.shellIntegration.enabled": false,
  };
  fs.mkdirSync(path.join(userData, "User"), { recursive: true });
  fs.writeFileSync(
    path.join(userData, "User", "settings.json"),
    JSON.stringify(settings, null, 2),
  );
}

/** The workspace: a copy of the sample project, with a stand-in driver script that only leaves a mark. */
/**
 * @param {string} workspace
 * @param {string} mark
 */
function writeWorkspace(workspace, mark) {
  fs.cpSync(SAMPLE_PROJECT, workspace, { recursive: true });
  const scripts = path.join(workspace, "scripts");
  fs.mkdirSync(scripts, { recursive: true });
  const standIn = path.join(scripts, "auto-build-loop.sh");
  fs.writeFileSync(standIn, `#!/bin/sh\necho "ran: $*" >> '${mark}'\n`);
  fs.chmodSync(standIn, 0o755);
}

/**
 * The editor runs a test suite only beside a development extension. This one
 * is empty (no code, no contributions), so the extension under test is the
 * copy installed from the .vsix, not the package's source.
 * @param {string} dir
 */
function writeSuiteHost(dir) {
  fs.mkdirSync(dir, { recursive: true });
  const manifest = {
    name: "cct-review-suite-host",
    publisher: "cct-test",
    version: "0.0.0",
    engines: { vscode: MANIFEST.engines.vscode },
  };
  fs.writeFileSync(path.join(dir, "package.json"), JSON.stringify(manifest));
}

/**
 * @returns {{ api: string, studio: string } | null | { error: string }}
 */
function liveMode() {
  const api = process.env[ENV_LIVE_API];
  const studio = process.env[ENV_LIVE_STUDIO];
  if (!api && !studio) {
    return null;
  }
  if (!api || !studio) {
    return {
      error: `set both ${ENV_LIVE_API} and ${ENV_LIVE_STUDIO}, or neither`,
    };
  }
  for (const [name, value] of [
    [ENV_LIVE_API, api],
    [ENV_LIVE_STUDIO, studio],
  ]) {
    const checked = checkLoopbackUrl(value);
    if (!checked.ok) {
      return { error: `${name} is refused: ${checked.why}` };
    }
  }
  return { api, studio };
}

async function main() {
  const required = process.env[ENV_REQUIRED] === "1";
  const editor = findEditor();
  if (!editor) {
    if (required) {
      say(
        `FAIL: in-editor test required (${ENV_REQUIRED}=1) but no VS Code found`,
      );
      return 1;
    }
    say(SKIPPED_LINE);
    return 0;
  }
  const live = liveMode();
  if (live && "error" in live) {
    say(`FAIL: ${live.error}`);
    return 1;
  }
  const cli = cliScript(editor);
  if (!fs.existsSync(cli)) {
    say(`FAIL: the editor's command-line tool is not at ${cli}`);
    return 1;
  }
  if (!fs.existsSync(VSIX)) {
    say(`FAIL: ${path.basename(VSIX)} not found: run npm run package first`);
    return 1;
  }

  const argvBefore = digest(USER_ARGV);
  const extensionsBefore = ownExtensionEntries();
  say(`editor: ${editor}`);
  say(`~/.vscode/argv.json before: ${argvBefore}`);
  say(
    `~/.vscode/extensions entries of ${EXTENSION_ID} before: ${extensionsBefore.length}`,
  );

  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), TMP_PREFIX));
  const portable = path.join(tmp, "p");
  const userData = path.join(portable, "d");
  const extensionsDir = path.join(portable, "x");
  const workspace = path.join(tmp, "w");
  const mark = path.join(tmp, "mark");
  const resultsFile = path.join(tmp, "results.json");
  const editorLog = path.join(tmp, "editor.log");
  const configFile = path.join(tmp, "suite.json");
  const suiteHost = path.join(tmp, "s");
  let failed = false;
  let child = null;
  const started = Date.now();
  try {
    if (userData.length + SOCKET_NAME_ALLOWANCE > SOCKET_PATH_LIMIT) {
      throw new Error(
        `the data path ${userData} is too long for the editor's socket path`,
      );
    }
    fs.mkdirSync(extensionsDir, { recursive: true });
    writeProfile(userData);
    writeWorkspace(workspace, mark);
    writeSuiteHost(suiteHost);
    fs.writeFileSync(
      configFile,
      JSON.stringify({
        extensionId: EXTENSION_ID,
        extensionsDir,
        workspace,
        mark,
        resultsFile,
        sampleRecord: SAMPLE_RECORD,
        live,
      }),
    );

    // FR-14.3: install the .vsix with the editor's own command-line tool.
    const env = cleanEnv(portable);
    const install = spawnSync(
      editor,
      [
        cli,
        "--install-extension",
        VSIX,
        "--force",
        "--extensions-dir",
        extensionsDir,
        "--user-data-dir",
        userData,
      ],
      {
        env: { ...env, ELECTRON_RUN_AS_NODE: "1" },
        encoding: "utf8",
        timeout: INSTALL_TIMEOUT_MS,
      },
    );
    if (install.status !== 0) {
      throw new Error(
        `installing the .vsix failed (exit ${install.status}): ${(install.stderr || install.stdout || "").trim()}`,
      );
    }
    say(
      `installed: ${path.basename(VSIX)} into the throwaway extensions directory`,
    );

    // FR-14.4: start the instance, keep its pid, end it after the time limit.
    const log = fs.openSync(editorLog, "a");
    child = spawn(
      editor,
      [
        "--user-data-dir",
        userData,
        "--extensions-dir",
        extensionsDir,
        "--extensionDevelopmentPath",
        suiteHost,
        "--extensionTestsPath",
        SUITE,
        "--disable-workspace-trust",
        "--skip-welcome",
        "--skip-release-notes",
        "--new-window",
        workspace,
      ],
      {
        env: { ...env, [ENV_SUITE_CONFIG]: configFile },
        stdio: ["ignore", log, log],
      },
    );
    const pid = child.pid;
    say(`instance started: pid ${pid}`);
    let timedOut = false;
    /** @type {Promise<number | null>} */
    const exited = new Promise((resolve) => {
      child.on("exit", (code) => resolve(code));
      child.on("error", () => resolve(null));
    });
    const timer = setTimeout(() => {
      timedOut = true;
      if (pid !== undefined && alive(pid)) {
        process.kill(pid, "SIGTERM");
        setTimeout(() => {
          if (alive(pid)) {
            process.kill(pid, "SIGKILL");
          }
        }, KILL_GRACE_MS);
      }
    }, TIME_LIMIT_MS);
    const code = await exited;
    clearTimeout(timer);
    fs.closeSync(log);
    const seconds = ((Date.now() - started) / 1000).toFixed(1);

    let results = null;
    try {
      results = JSON.parse(fs.readFileSync(resultsFile, "utf8"));
    } catch {
      results = null;
    }
    const checks =
      results && Array.isArray(results.checks) ? results.checks : [];
    for (const check of checks) {
      say(
        `${check.ok ? "PASS" : "FAIL"} ${check.n}. ${check.name}${check.ok ? "" : `: ${check.detail}`}`,
      );
    }
    const leftOut =
      results && Array.isArray(results.leftOut) ? results.leftOut : [];
    for (const item of leftOut) {
      say(`LEFT OUT ${item} (live mode: needs the stand-in server)`);
    }
    const passed = checks.filter((c) => c.ok).length;
    const failedChecks = checks.length - passed;
    if (timedOut) {
      say(
        `FAIL: the instance did not exit within ${TIME_LIMIT_MS / 1000} s and was ended by its pid ${pid}`,
      );
      failed = true;
    } else if (code !== 0) {
      say(`FAIL: the instance exited with ${code}`);
      failed = true;
    }
    if (!results) {
      say("FAIL: the suite wrote no results");
      failed = true;
    }
    if (failedChecks > 0) {
      failed = true;
    }

    // SC-2: no process the launcher started is left.
    const deadline = Date.now() + LEFTOVER_WAIT_MS;
    let left = processesUsing(tmp);
    while (left.length > 0 && Date.now() < deadline) {
      await sleep(500);
      left = processesUsing(tmp);
    }
    if (left.length > 0) {
      say(
        `FAIL: processes of the instance are still running: ${left.join(", ")}`,
      );
      failed = true;
    }
    if (failed && fs.existsSync(editorLog)) {
      const tail = fs
        .readFileSync(editorLog, "utf8")
        .split("\n")
        .slice(-40)
        .join("\n");
      say(`--- the last lines of the instance's output ---\n${tail}\n---`);
    }
    say(
      `in-editor: ${passed} passed, ${failedChecks} failed, ${leftOut.length} left out` +
        `${live ? " (live mode)" : ""}; exit ${code}; ${seconds} s` +
        `${results && results.version ? `; VS Code ${results.version}` : ""}`,
    );
  } catch (error) {
    say(`FAIL: ${error instanceof Error ? error.message : String(error)}`);
    failed = true;
    if (child && child.pid !== undefined && alive(child.pid)) {
      process.kill(child.pid, "SIGKILL");
    }
  } finally {
    // FR-14.2: the owner's argv.json and extensions are untouched.
    const argvAfter = digest(USER_ARGV);
    const extensionsAfter = ownExtensionEntries();
    say(`~/.vscode/argv.json after: ${argvAfter}`);
    say(
      `~/.vscode/extensions entries of ${EXTENSION_ID} after: ${extensionsAfter.length}`,
    );
    if (argvAfter !== argvBefore) {
      say("FAIL: ~/.vscode/argv.json changed during the run");
      failed = true;
    }
    if (extensionsAfter.some((e) => !extensionsBefore.includes(e))) {
      say(`FAIL: ~/.vscode/extensions gained an entry of ${EXTENSION_ID}`);
      failed = true;
    }
    if (process.env[ENV_KEEP] === "1") {
      say(`kept: ${tmp}`);
    } else {
      fs.rmSync(tmp, { recursive: true, force: true });
    }
  }
  say(failed ? "RESULT: FAIL" : "RESULT: PASS");
  return failed ? 1 : 0;
}

main().then(
  (code) => process.exit(code),
  (error) => {
    say(`FAIL: ${error instanceof Error ? error.stack : String(error)}`);
    process.exit(1);
  },
);
