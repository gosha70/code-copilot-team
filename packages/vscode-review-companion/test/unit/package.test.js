"use strict";

// FR-1 (the manifest), FR-13 (the package's file list), FR-10 (the source
// scan), FR-11/FR-12 (messages), FR-5 (the page tab's document) and SC-6
// (the launcher with no editor).

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs");
const path = require("path");
const { execFileSync, spawnSync } = require("child_process");
const C = require("../../src/constants");
const { messageFor, placedMessage } = require("../../src/messages");
const { pageHtml } = require("../../src/page");
const { PACKAGE_DIR } = require("./helpers");
const { loadWithEditor } = require("./editor");

const manifest = JSON.parse(
  fs.readFileSync(path.join(PACKAGE_DIR, "package.json"), "utf8"),
);
const WORDS_THE_EXTENSION_NEVER_USES = /approv|pass|gate/i;

test('manifest: six commands, each titled "CCT Review:"', () => {
  const commands = manifest.contributes.commands;
  assert.deepEqual(
    commands.map((c) => c.command),
    [...C.COMMANDS],
  );
  for (const c of commands) {
    assert.match(c.title, /^CCT Review: /);
    assert.doesNotMatch(c.title, WORDS_THE_EXTENSION_NEVER_USES);
  }
});

test("manifest: two settings with machine scope and the documented defaults", () => {
  const properties = manifest.contributes.configuration.properties;
  assert.deepEqual(Object.keys(properties).sort(), [
    "cctReview.apiUrl",
    "cctReview.studioUrl",
  ]);
  assert.equal(properties["cctReview.apiUrl"].default, "http://127.0.0.1:8765");
  assert.equal(
    properties["cctReview.studioUrl"].default,
    "http://127.0.0.1:3000",
  );
  for (const p of Object.values(properties)) {
    assert.equal(p.scope, "machine");
    assert.equal(p.type, "string");
  }
});

test("manifest: nothing else contributed, no runtime dependency, no activation event, no untrusted-workspace claim", () => {
  assert.deepEqual(Object.keys(manifest.contributes).sort(), [
    "commands",
    "configuration",
  ]);
  assert.ok(
    !manifest.dependencies || Object.keys(manifest.dependencies).length === 0,
  );
  assert.ok(
    !manifest.activationEvents || manifest.activationEvents.length === 0,
  );
  assert.ok(!manifest.capabilities);
  assert.equal(manifest.main, "./src/extension.js");
  assert.equal(manifest.engines.vscode, "^1.151.0");
});

test("manifest: the FR-12 sentence is in the description", () => {
  assert.ok(manifest.description.includes(C.ENFORCEMENT_LINE));
});

test("manifest: the scripts of FR-13 and the four development dependencies, pinned exactly", () => {
  for (const script of ["check", "test", "package", "test:editor"]) {
    assert.equal(typeof manifest.scripts[script], "string", script);
  }
  assert.deepEqual(manifest.devDependencies, {
    "@types/node": "22.20.8",
    "@types/vscode": "1.150.0",
    "@vscode/vsce": "4.1.1",
    typescript: "5.7.3",
  });
});

test("manifest: the URL defaults are not repeated in the code", () => {
  for (const file of sourceFiles()) {
    const text = fs.readFileSync(path.join(PACKAGE_DIR, file), "utf8");
    assert.doesNotMatch(text, /8765|:3000/, file);
  }
});

/** The files `vsce ls` says the .vsix holds. */
function packagedFiles() {
  const vsce = path.join(
    path.dirname(require.resolve("@vscode/vsce/package.json")),
    "vsce",
  );
  const out = execFileSync(
    process.execPath,
    [vsce, "ls", "--no-dependencies"],
    { cwd: PACKAGE_DIR, encoding: "utf8" },
  );
  return out
    .split("\n")
    .map((l) => l.trim())
    .filter(Boolean)
    .sort();
}

function sourceFiles() {
  return fs
    .readdirSync(path.join(PACKAGE_DIR, "src"))
    .filter((f) => f.endsWith(".js"))
    .map((f) => `src/${f}`)
    .sort();
}

test("package: vsce ls lists the manifest, the shipped source, the README and the licence, and no test file", () => {
  const listed = packagedFiles();
  assert.deepEqual(
    listed,
    ["LICENSE", "README.md", "package.json", ...sourceFiles()].sort(),
  );
  assert.ok(!listed.some((f) => f.startsWith("test/") || f.includes(".test.")));
});

// FR-10: what the shipped source must not contain. Each entry is a pattern
// and why; the scan runs over every file vsce ls lists.
const FORBIDDEN = [
  // import('./x') is how a type of the package's own is named in a comment.
  [
    /\bimport\s*\(\s*(?!["']\.\/)|getBuiltinModule|createRequire/,
    "loads a module unseen",
  ],
  [
    /\bexecuteCommand\b/,
    "an editor command (one can press Enter in a terminal or start a process)",
  ],
  [/\btasks\b|startDebugging/, "a task or debug session starts a process"],
  [/\bshellPath\b|\bshellArgs\b/, "a terminal that starts a chosen program"],
  [
    /\b(spawn|spawnSync|exec|execSync|execFile|execFileSync|fork)\s*\(/,
    "starts a process",
  ],
  [
    /\b(writeFile|writeFileSync|appendFile|appendFileSync|mkdir|mkdirSync|mkdtemp|mkdtempSync|rm|rmSync|rmdir|rmdirSync|unlink|unlinkSync|rename|renameSync|copyFile|copyFileSync|cp|cpSync|symlink|symlinkSync|link|linkSync|chmod|chmodSync|chown|chownSync|truncate|truncateSync|createWriteStream|utimes|utimesSync|open|openSync)\s*\(/,
    "writes, creates, renames or removes a file",
  ],
  [
    /\bfetch\s*\(|XMLHttpRequest|WebSocket|EventSource/,
    "a request outside the two GETs",
  ],
  [
    /workspace\.fs\b|applyEdit|WorkspaceEdit|registerFileSystemProvider|\.save\(|saveAll/,
    "a write through the editor",
  ],
  [/openExternal|clipboard/, "an external browser or the clipboard"],
  [
    /createFileSystemWatcher|setInterval|registerTreeDataProvider|createStatusBarItem|createTreeView/,
    "a watcher, polling, a view or a status bar item",
  ],
  [/review-decide\.sh|auto-build-loop\.sh["'`]\s*,/, "runs a script"],
];

// The only modules the shipped source loads, besides its own files. Anything
// else (a process, socket or network module, with or without "node:") is a
// finding, and so is a require whose name is not written out.
const ALLOWED_MODULES = ["vscode", "fs", "path", "http"];

/**
 * @param {string} file
 * @param {string} text
 * @returns {string[]} the findings
 */
function scan(file, text) {
  /** @type {string[]} */
  const findings = [];
  for (const [pattern, why] of FORBIDDEN) {
    const match = text.match(/** @type {RegExp} */ (pattern));
    if (match) {
      findings.push(`${file}: ${why}: ${match[0]}`);
    }
  }
  for (const m of text.matchAll(/\brequire\b(?:\(\s*["']([^"']*)["']\s*\))?/g)) {
    const name = m[1] ?? "";
    if (!name.startsWith("./") && !ALLOWED_MODULES.includes(name)) {
      findings.push(`${file}: a module that is not allowed: ${m[0]}`);
    }
  }
  if (
    file !== "src/api.js" &&
    /require\(\s*["']http["']\s*\)|\bhttp\.(get|request)\b/.test(text)
  ) {
    findings.push(`${file}: http outside src/api.js`);
  }
  for (const m of text.matchAll(/method:\s*["'](\w+)["']/g)) {
    if (m[1] !== "GET") {
      findings.push(`${file}: a ${m[1]} request`);
    }
  }
  for (const m of text.matchAll(/\bhttp\.request\(([^)]*)\)/g)) {
    if (!/method:\s*["']GET["']/.test(m[1])) {
      findings.push(`${file}: an http.request without method GET`);
    }
  }
  for (const m of text.matchAll(/sendText\(([^)]*)\)/g)) {
    if (!/,\s*false\s*$/.test(m[1])) {
      findings.push(`${file}: sendText without false (it would press Enter)`);
    }
  }
  return findings;
}

test("source scan: the scanner finds what it looks for", () => {
  const planted = [
    'const cp = require("child_process");',
    "fs.writeFileSync(p, x);",
    'fetch("http://x")',
    "terminal.sendText(text);",
    "terminal.sendText(text, true);",
    'http.request(url, { method: "POST" }, cb)',
    "vscode.env.openExternal(uri)",
    "vscode.workspace.fs.writeFile(uri, data)",
    'vscode.commands.executeCommand("workbench.action.terminal.sendSequence", { text: "\\r" });',
    "vscode.tasks.executeTask(task);",
    "const { tasks } = vscode;",
    'require("node:https").get(url);',
    'require("node:child_process");',
    'require("node:net");',
    'require("https");',
    "require(name);",
    'await import("node:child_process");',
    'vscode.window.createTerminal({ shellPath: "/bin/sh", shellArgs: ["-c", text] });',
    "vscode.window.createTerminal({ shellPath, shellArgs });",
  ];
  for (const line of planted) {
    assert.ok(scan("src/x.js", line).length > 0, line);
  }
  assert.ok(scan("src/x.js", 'const http = require("http");').length > 0);
});

test("source scan: no file write, no process, no request but the two GETs, Enter never pressed (SC-4)", () => {
  const shipped = packagedFiles().filter((f) => f.endsWith(".js"));
  assert.deepEqual(shipped, sourceFiles());
  /** @type {string[]} */
  const findings = [];
  for (const file of shipped) {
    findings.push(
      ...scan(file, fs.readFileSync(path.join(PACKAGE_DIR, file), "utf8")),
    );
  }
  assert.deepEqual(findings, []);
  const api = fs.readFileSync(path.join(PACKAGE_DIR, "src", "api.js"), "utf8");
  assert.equal(
    (api.match(/http\.request\(/g) || []).length,
    1,
    "one request function",
  );
  const extension = fs.readFileSync(
    path.join(PACKAGE_DIR, "src", "extension.js"),
    "utf8",
  );
  assert.equal(
    (extension.match(/sendText\(/g) || []).length,
    1,
    "one terminal placement",
  );
});

test("in-editor suite: in live mode the page check's name does not say the script ran", () => {
  const { pageCheckName } = loadWithEditor(
    path.join(PACKAGE_DIR, "test", "editor", "suite", "index.js"),
  );
  assert.match(pageCheckName(false), /and the page script ran$/);
  assert.match(pageCheckName(true), /script ran is not checked in live mode/);
});

test("messages: one per reason, the closed list, and none says approve, pass or gate", () => {
  const detail = {
    folders: ["/w"],
    passedOver: 2,
    setting: "apiUrl",
    why: "it is not a URL",
    url: "http://127.0.0.1:1/x",
    cctDir: "/w/.cct",
    status: 500,
    relative: "specs/f/spec.md",
  };
  assert.deepEqual(Object.values(C.REASONS).sort(), [
    "api_unreachable",
    "cancelled",
    "file_missing",
    "file_not_text",
    "invalid_setting",
    "no_changed_files",
    "no_run",
    "no_workspace",
    "nothing_to_place",
    "path_refused",
    "record_unreadable",
    "run_not_served",
    "studio_unreachable",
  ]);
  for (const reason of Object.values(C.REASONS)) {
    const message = messageFor(reason, detail);
    if (reason === C.REASONS.CANCELLED) {
      assert.equal(message, null);
      continue;
    }
    assert.equal(typeof message, "string", reason);
    assert.doesNotMatch(
      String(message),
      WORDS_THE_EXTENSION_NEVER_USES,
      reason,
    );
  }
  assert.match(String(messageFor("no_workspace")), /open the project folder/i);
  assert.match(
    String(messageFor("no_run", detail)),
    /\.cct\/auto-build\/ and \.cct\/auto-build-archive\//,
  );
  assert.match(String(messageFor("no_run", detail)), /2 ledger directories/);
  assert.match(
    String(messageFor("run_not_served", detail)),
    /CCT_SA_AUTO_BUILD_ROOT/,
  );
  assert.match(String(messageFor("run_not_served", detail)), /\/w\/\.cct/);
  assert.match(
    String(messageFor("studio_unreachable", detail)),
    /http:\/\/127\.0\.0\.1:1\/x/,
  );
  assert.match(
    String(messageFor("file_missing", detail)),
    /specs\/f\/spec\.md/,
  );
  assert.match(
    String(messageFor("nothing_to_place", { offered: [] })),
    /carries no command/,
  );
  const notOffered = String(
    messageFor("nothing_to_place", { offered: ["/review-decide approve"] }),
  );
  assert.match(notOffered, /not one the record offers/);
  assert.doesNotMatch(notOffered, WORDS_THE_EXTENSION_NEVER_USES);
  const placed = placedMessage(C.TERMINAL_NAME, "/review-decide retry");
  assert.match(placed, /not run/);
  assert.match(placed, /CCT review/);
  for (const text of ["/review-decide retry", "scripts/x.sh f --resume"]) {
    assert.match(
      placedMessage(C.TERMINAL_NAME, text),
      /Clear any text already on the line first/,
    );
  }
});

test("messages: a refused path is not echoed", () => {
  const message = String(
    messageFor("path_refused", { relative: "../../etc/passwd" }),
  );
  assert.doesNotMatch(message, /etc\/passwd/);
});

test("page tab: a frame around the page and nothing else, its origin the only frame source", () => {
  const html = pageHtml("http://127.0.0.1:3000/runs/k-1");
  assert.match(
    html,
    /content="default-src 'none'; frame-src http:\/\/127\.0\.0\.1:3000; style-src 'unsafe-inline'"/,
  );
  assert.match(html, /<iframe src="http:\/\/127\.0\.0\.1:3000\/runs\/k-1"/);
  assert.doesNotMatch(html, /<script/i);
  assert.equal((html.match(/<iframe/g) || []).length, 1);
});

test("launcher: no VS Code found prints the SKIPPED line and exits 0; required, it exits 1 (SC-6)", () => {
  const launcher = path.join(PACKAGE_DIR, "test", "editor", "launch.js");
  /** @type {NodeJS.ProcessEnv} */
  const env = {
    ...process.env,
    CCT_VSCODE_BIN: path.join(PACKAGE_DIR, "no-such-dir", "Code"),
  };
  delete env.CCT_VSCODE_REQUIRED;
  delete env.CCT_REVIEW_LIVE_API_URL;
  delete env.CCT_REVIEW_LIVE_STUDIO_URL;
  const skipped = spawnSync(process.execPath, [launcher], {
    env,
    encoding: "utf8",
  });
  assert.equal(skipped.status, 0);
  assert.equal(
    skipped.stdout.trim(),
    "SKIPPED: in-editor test not run: no VS Code found",
  );
  const required = spawnSync(process.execPath, [launcher], {
    env: { ...env, CCT_VSCODE_REQUIRED: "1" },
    encoding: "utf8",
  });
  assert.equal(required.status, 1);
  assert.doesNotMatch(required.stdout, /SKIPPED/);
});
