"use strict";

// FR-9: which terminal a placed command goes to. The real command handler
// runs against a stand-in for the editor's API and a loopback server that
// answers with the record; nothing here starts an editor or a shell.

const test = require("node:test");
const assert = require("node:assert/strict");
const http = require("http");
const Module = require("module");
const C = require("../../src/constants");
const { tempDir, writeState, sampleRecord } = require("./helpers");

const DECIDE = "/review-decide retry";

/** The part of the editor's API the extension uses, with every terminal's input recorded. */
const editor = {
  /** @type {any[]} */ terminals: [],
  /** @type {any} */ active: undefined,
  /** @type {any[]} */ folders: [],
  /** @type {string[]} */ messages: [],
  /** @type {Map<string, (...args: any[]) => Promise<any>>} */ commands:
    new Map(),
  /** @type {(items: any[]) => any} */ pick: (items) => items[0],
  apiUrl: "",
};

/** @param {{ name: string, cwd?: { fsPath: string } }} options */
function createTerminal(options) {
  const terminal = {
    name: options.name,
    creationOptions: options,
    /** @type {{ code: number } | undefined} */ exitStatus: undefined,
    /** @type {[string, boolean | undefined][]} */ sent: [],
    show: () => {
      editor.active = terminal;
    },
    /** @param {string} text @param {boolean} [enter] */
    sendText: (text, enter) => {
      terminal.sent.push([text, enter]);
    },
  };
  editor.terminals.push(terminal);
  return terminal;
}

const vscode = {
  window: {
    createTerminal,
    get activeTerminal() {
      return editor.active;
    },
    get terminals() {
      return editor.terminals;
    },
    showQuickPick: async (/** @type {any[]} */ items) => editor.pick(items),
    showInformationMessage: async (/** @type {string} */ m) =>
      void editor.messages.push(m),
    showWarningMessage: async () => undefined,
    showErrorMessage: async () => undefined,
  },
  workspace: {
    get workspaceFolders() {
      return editor.folders.map((fsPath) => ({
        uri: { scheme: "file", fsPath },
      }));
    },
    getConfiguration: () => ({
      inspect: () => ({ globalValue: editor.apiUrl }),
    }),
    registerTextDocumentContentProvider: () => ({}),
    onDidCloseTextDocument: () => ({}),
  },
  commands: {
    registerCommand: (/** @type {string} */ id, /** @type {any} */ handler) => {
      editor.commands.set(id, handler);
      return {};
    },
  },
  Uri: { file: (/** @type {string} */ fsPath) => ({ fsPath }) },
};

const moduleLoader = /** @type {any} */ (Module);
const load = moduleLoader._load;
moduleLoader._load = (
  /** @type {string} */ request,
  /** @type {any[]} */ ...rest
) => (request === "vscode" ? vscode : load(request, ...rest));
const { activate } = require("../../src/extension");
moduleLoader._load = load;
activate(/** @type {any} */ ({ subscriptions: [] }));

/** A record that offers both placeable shapes. */
function record() {
  const sample = sampleRecord();
  const resume = `${C.RESUME_COMMAND_SCRIPT} ${sample.feature_id} ${C.RESUME_FLAG}`;
  sample.decision.resume_command = resume;
  sample.decision.escalations = [
    {
      ...sample.decision.escalations[0],
      review_decide: {
        command: C.REVIEW_DECIDE_COMMAND,
        choices: [...C.REVIEW_DECIDE_CHOICES],
      },
    },
  ];
  return { sample, resume };
}

/**
 * Workspace folders that each hold the sample's run, and the API that serves it.
 * @param {import('node:test').TestContext} t
 * @param {number} [count]
 */
async function setUp(t, count = 1) {
  const { sample, resume } = record();
  const server = http.createServer((_req, res) => {
    res.writeHead(200, { "content-type": "application/json" });
    res.end(JSON.stringify(sample));
  });
  await new Promise((resolve) =>
    server.listen(0, "127.0.0.1", () => resolve(undefined)),
  );
  t.after(() => {
    server.closeAllConnections();
    server.close();
  });
  const address = /** @type {import('net').AddressInfo} */ (server.address());
  editor.apiUrl = `http://127.0.0.1:${address.port}`;
  editor.terminals = [];
  editor.active = undefined;
  editor.messages = [];
  editor.folders = Array.from({ length: count }, () => {
    const folder = tempDir(t);
    writeState(folder, `${C.LEDGER_DIRS[0]}/${sample.feature_id}`, {
      feature_id: sample.feature_id,
      attempt_id: sample.key,
      status: "paused",
    });
    return folder;
  });
  return { resume, folder: editor.folders[0] };
}

/** @param {string} text */
async function place(text) {
  const handler = editor.commands.get(C.COMMAND_PLACE_COMMAND);
  assert.ok(handler);
  const result = await handler(text);
  assert.equal(result.ok, true, JSON.stringify(result));
  return result;
}

for (const shape of ["resume", "review-decide"]) {
  test(`placement: with another terminal active in another folder, the ${shape} text goes to the extension's own terminal in the run's folder`, async (t) => {
    const { resume, folder } = await setUp(t);
    const text = shape === "resume" ? resume : DECIDE;
    // The person's own terminal has the extension's name too: a name is not ownership.
    const other = createTerminal({
      name: C.TERMINAL_NAME,
      cwd: vscode.Uri.file(tempDir(t)),
    });
    editor.active = other;
    await place(text);
    assert.deepEqual(other.sent, [], "the other terminal received something");
    assert.equal(editor.terminals.length, 2);
    const own = editor.terminals[1];
    assert.equal(own.name, C.TERMINAL_NAME);
    assert.equal(own.creationOptions.cwd.fsPath, folder);
    assert.deepEqual(own.sent, [[text, false]]);
    assert.equal(editor.active, own, "the extension's terminal is not shown");
  });
}

test("placement: the extension's terminal is reused while it is open, and created again once closed", async (t) => {
  const { resume, folder } = await setUp(t);
  await place(DECIDE);
  const first = editor.terminals[0];
  const other = createTerminal({ name: "other" });
  editor.active = other;
  await place(resume);
  assert.deepEqual(first.sent, [
    [DECIDE, false],
    [resume, false],
  ]);
  first.exitStatus = { code: 0 };
  editor.active = other;
  await place(resume);
  assert.equal(first.sent.length, 2, "text sent to a closed terminal");
  assert.deepEqual(other.sent, []);
  assert.equal(editor.terminals.length, 3);
  assert.equal(editor.terminals[2].creationOptions.cwd.fsPath, folder);
  assert.deepEqual(editor.terminals[2].sent, [[resume, false]]);
});

test("placement: runs of two workspace folders have a terminal each", async (t) => {
  const { resume } = await setUp(t, 2);
  t.after(() => {
    editor.pick = (items) => items[0];
  });
  for (const index of [0, 1]) {
    editor.pick = (items) => items[index];
    await place(resume);
  }
  assert.equal(editor.terminals.length, 2);
  assert.deepEqual(
    editor.terminals.map((t) => t.creationOptions.cwd.fsPath).sort(),
    [...editor.folders].sort(),
  );
  for (const terminal of editor.terminals) {
    assert.deepEqual(terminal.sent, [[resume, false]]);
  }
});

test("placement: the message says a /review-decide text is a Claude Code command, and only that one", async (t) => {
  const { resume } = await setUp(t);
  await place(DECIDE);
  await place(resume);
  assert.equal(editor.messages.length, 2);
  assert.match(editor.messages[0], /not run.*Claude Code/);
  assert.match(editor.messages[1], /not run/);
  assert.doesNotMatch(editor.messages[1], /Claude Code/);
});
