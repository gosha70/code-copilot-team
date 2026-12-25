"use strict";

// A stand-in for the part of the editor's API the extension uses, so the real
// command handlers run in a unit test. Nothing here starts an editor or a shell.

const http = require("http");
const Module = require("module");
const C = require("../../src/constants");
const { tempDir, writeState } = require("./helpers");

/** The part of the editor's API the extension uses, with every terminal's input recorded. */
const editor = {
  /** @type {any[]} */ terminals: [],
  /** @type {any} */ active: undefined,
  /** @type {any[]} */ folders: [],
  /** @type {string[]} */ messages: [],
  /** @type {string[]} */ problems: [],
  /** @type {string[]} */ shown: [],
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
    showWarningMessage: async (/** @type {string} */ m) =>
      void editor.problems.push(m),
    showErrorMessage: async (/** @type {string} */ m) =>
      void editor.problems.push(m),
    showTextDocument: async (/** @type {any} */ d) =>
      void editor.shown.push(d.uri.fsPath),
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
    openTextDocument: async (/** @type {any} */ uri) => ({ uri }),
    registerTextDocumentContentProvider: () => ({}),
    onDidCloseTextDocument: () => ({}),
  },
  commands: {
    registerCommand: (/** @type {string} */ id, /** @type {any} */ handler) => {
      editor.commands.set(id, handler);
      return {};
    },
  },
  QuickPickItemKind: { Separator: -1, Default: 0 },
  Uri: {
    file: (/** @type {string} */ fsPath) => ({ fsPath }),
    from: (/** @type {{ path: string }} */ parts) => ({
      ...parts,
      fsPath: parts.path,
    }),
  },
};

/**
 * Load a module that requires "vscode", with the stand-in in its place.
 * @param {string} file an absolute path
 */
function loadWithEditor(file) {
  const moduleLoader = /** @type {any} */ (Module);
  const load = moduleLoader._load;
  moduleLoader._load = (
    /** @type {string} */ request,
    /** @type {any[]} */ ...rest
  ) => (request === "vscode" ? vscode : load(request, ...rest));
  try {
    return require(file);
  } finally {
    moduleLoader._load = load;
  }
}

loadWithEditor(require.resolve("../../src/extension")).activate(
  /** @type {any} */ ({ subscriptions: [] }),
);

/**
 * Workspace folders that each hold the record's run, and the API that serves it.
 * @param {import('node:test').TestContext} t
 * @param {any} sample the record the API answers with
 * @param {number} [count]
 */
async function openWorkspace(t, sample, count = 1) {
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
  editor.problems = [];
  editor.shown = [];
  editor.folders = Array.from({ length: count }, () => {
    const folder = tempDir(t);
    writeState(folder, `${C.LEDGER_DIRS[0]}/${sample.feature_id}`, {
      feature_id: sample.feature_id,
      attempt_id: sample.key,
      status: "paused",
    });
    return folder;
  });
  return editor.folders[0];
}

module.exports = {
  editor,
  vscode,
  createTerminal,
  loadWithEditor,
  openWorkspace,
};
