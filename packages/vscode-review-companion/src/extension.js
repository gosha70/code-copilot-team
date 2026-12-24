"use strict";

// The part that touches the editor: five commands, the page tab, the
// read-only "what the run waits for" document and the terminal placement.
// Every command returns an FR-11 result and keeps no record between runs.

const vscode = require("vscode");
const path = require("path");
const C = require("./constants");
const { findRuns } = require("./runs");
const { resolveInside } = require("./paths");
const { checkLoopbackUrl, fetchRecord, checkPage } = require("./api");
const { decisionLines, placeableCommands } = require("./decision");
const { evidenceItems, STATE_OPENABLE, STATE_REFUSED } = require("./evidence");
const {
  messageFor,
  placedMessage,
  unreadableLedgers,
  DOCUMENT_GONE,
} = require("./messages");
const { pageHtml } = require("./page");

/** @type {Set<string>} */
const ERROR_REASONS = new Set([
  C.REASONS.INVALID_SETTING,
  C.REASONS.API_UNREACHABLE,
  C.REASONS.RUN_NOT_SERVED,
  C.REASONS.RECORD_UNREADABLE,
  C.REASONS.STUDIO_UNREACHABLE,
  C.REASONS.PATH_REFUSED,
]);

/**
 * @param {string} reason
 * @param {Record<string, any>} [detail]
 * @returns {{ ok: false, reason: string } & Record<string, any>}
 */
function fail(reason, detail = {}) {
  const message = messageFor(reason, detail);
  if (message && ERROR_REASONS.has(reason)) {
    void vscode.window.showErrorMessage(message);
  } else if (message) {
    void vscode.window.showWarningMessage(message);
  }
  return { ...detail, ok: false, reason };
}

/** @returns {Promise<{ ok: true, run: import('./runs').WorkspaceRun } | { ok: false, reason: string }>} */
async function pickRun() {
  const folders = vscode.workspace.workspaceFolders || [];
  if (folders.length === 0) {
    return fail(C.REASONS.NO_WORKSPACE);
  }
  const runs = [];
  let passedOver = 0;
  for (const folder of folders) {
    if (folder.uri.scheme !== "file") {
      continue;
    }
    const found = findRuns(folder.uri.fsPath);
    runs.push(...found.runs);
    passedOver += found.passedOver;
  }
  if (runs.length === 0) {
    return fail(C.REASONS.NO_RUN, {
      folders: folders.map((f) => f.uri.fsPath),
      passedOver,
    });
  }
  if (runs.length === 1) {
    return { ok: true, run: runs[0] };
  }
  const items = runs.map((run) => ({
    label: run.feature_id,
    description: `${run.key} · ${run.status ?? "no status"} · last written ${run.updated}`,
    detail: `${path.basename(run.folder)}: ${run.ledger}`,
    run,
  }));
  const placeHolder =
    passedOver > 0
      ? `Pick a run (${unreadableLedgers(passedOver)})`
      : "Pick a run";
  const chosen = await vscode.window.showQuickPick(items, {
    placeHolder,
    ignoreFocusOut: true,
  });
  if (!chosen) {
    return fail(C.REASONS.CANCELLED);
  }
  return { ok: true, run: chosen.run };
}

/**
 * FR-4: the user's own value, or the manifest's default. A workspace's
 * settings file cannot set these (machine scope), and is not read here.
 * @param {string} key
 * @returns {{ ok: true, base: string } | { ok: false, reason: string }}
 */
function readSetting(key) {
  const inspected = vscode.workspace
    .getConfiguration(C.CONFIG_SECTION)
    .inspect(key);
  const value = inspected
    ? (inspected.globalValue ?? inspected.defaultValue)
    : undefined;
  const checked = checkLoopbackUrl(value);
  if (!checked.ok) {
    return fail(C.REASONS.INVALID_SETTING, { setting: key, why: checked.why });
  }
  return checked;
}

/**
 * @param {import('./runs').WorkspaceRun} run
 * @returns {Promise<{ ok: true, record: any } | { ok: false, reason: string }>}
 */
async function getRecord(run) {
  const api = readSetting(C.SETTING_API_URL);
  if (!api.ok) {
    return api;
  }
  const answer = await fetchRecord(api.base, run);
  if (!answer.ok) {
    return fail(answer.reason, {
      url: answer.url,
      status: answer.status,
      cctDir: path.join(run.folder, C.CCT_DIR),
    });
  }
  return answer;
}

/** @type {Map<string, vscode.WebviewPanel>} */
const panels = new Map();
/** @type {Map<string, string>} */
const documents = new Map();
let documentCount = 0;
/** The extension's own terminals, one per run folder. @type {Map<string, vscode.Terminal>} */
const terminals = new Map();

async function openReviewPage() {
  const picked = await pickRun();
  if (!picked.ok) {
    return picked;
  }
  const { run } = picked;
  const studio = readSetting(C.SETTING_STUDIO_URL);
  if (!studio.ok) {
    return studio;
  }
  const record = await getRecord(run);
  if (!record.ok) {
    return record;
  }
  const page = await checkPage(studio.base, run.key);
  if (!page.ok) {
    return fail(page.reason, { url: page.url });
  }
  // Two folders may hold runs with the same key, so a panel is the
  // folder's and the key's together.
  const panelKey = `${run.folder}\u0000${run.key}`;
  const title = `CCT review: ${run.feature_id}`;
  let panel = panels.get(panelKey);
  if (panel) {
    panel.title = title;
    panel.webview.html = pageHtml(page.url);
    panel.reveal();
  } else {
    panel = vscode.window.createWebviewPanel(
      C.PAGE_VIEW_TYPE,
      title,
      vscode.ViewColumn.Active,
      { enableScripts: true, localResourceRoots: [] },
    );
    panel.onDidDispose(() => panels.delete(panelKey));
    panels.set(panelKey, panel);
    panel.webview.html = pageHtml(page.url);
  }
  return { ok: true, key: run.key, url: page.url };
}

/** @param {string} fsPath */
async function showFile(fsPath) {
  const document = await vscode.workspace.openTextDocument(
    vscode.Uri.file(fsPath),
  );
  await vscode.window.showTextDocument(document, { preview: false });
}

async function openSpec() {
  const picked = await pickRun();
  if (!picked.ok) {
    return picked;
  }
  const { run } = picked;
  const relative = `${C.SPECS_DIR}/${run.feature_id}/${C.SPEC_FILE}`;
  const resolved = resolveInside(run.folder, relative);
  if (!resolved.ok) {
    return fail(resolved.reason, { relative });
  }
  await showFile(resolved.path);
  return { ok: true, path: resolved.path, relative };
}

/** @param {unknown} arg an evidence id, or { id } */
function evidenceIdOf(arg) {
  if (typeof arg === "string") {
    return arg;
  }
  if (
    arg &&
    typeof arg === "object" &&
    typeof (/** @type {any} */ (arg).id) === "string"
  ) {
    return /** @type {any} */ (arg).id;
  }
  return null;
}

/** @param {unknown} arg */
async function openEvidence(arg) {
  const picked = await pickRun();
  if (!picked.ok) {
    return picked;
  }
  const { run } = picked;
  const record = await getRecord(run);
  if (!record.ok) {
    return record;
  }
  const items = evidenceItems(record.record, run.folder);
  const wanted = evidenceIdOf(arg);
  let item;
  if (wanted !== null) {
    item = items.find((i) => i.id === wanted);
    if (!item) {
      return fail(C.REASONS.FILE_MISSING, {
        relative: `the evidence entry ${wanted}`,
      });
    }
  } else {
    const openable = items.filter((i) => i.state === STATE_OPENABLE);
    const others = items.filter((i) => i.state !== STATE_OPENABLE);
    /** @type {any[]} */
    const picks = openable.map((i) => ({
      label: i.label,
      description: i.path ?? "",
      item: i,
    }));
    if (others.length > 0) {
      if (openable.length > 0) {
        picks.push({
          label: "Not in the workspace",
          kind: vscode.QuickPickItemKind.Separator,
        });
      }
      for (const i of others) {
        picks.push({
          label: i.label,
          description:
            i.state === STATE_REFUSED
              ? "refused: leads outside the workspace"
              : `missing: ${i.path ?? ""}`,
          item: i,
        });
      }
    }
    const chosen = await vscode.window.showQuickPick(picks, {
      placeHolder: "Open an evidence file of the run",
      ignoreFocusOut: true,
    });
    if (!chosen || !chosen.item) {
      return fail(C.REASONS.CANCELLED);
    }
    item = chosen.item;
  }
  if (item.state === STATE_REFUSED) {
    return fail(C.REASONS.PATH_REFUSED, { id: item.id });
  }
  if (item.state !== STATE_OPENABLE || !item.fsPath) {
    return fail(C.REASONS.FILE_MISSING, { id: item.id, relative: item.path });
  }
  await showFile(item.fsPath);
  return { ok: true, id: item.id, path: item.fsPath, relative: item.path };
}

async function showWaitsFor() {
  const picked = await pickRun();
  if (!picked.ok) {
    return picked;
  }
  const { run } = picked;
  const record = await getRecord(run);
  if (!record.ok) {
    return record;
  }
  const text =
    decisionLines(record.record, new Date().toISOString()).join("\n") + "\n";
  documentCount += 1;
  const uri = vscode.Uri.from({
    scheme: C.WAITS_FOR_SCHEME,
    path: `/${run.key}/what-the-run-waits-for.txt`,
    query: String(documentCount),
  });
  documents.set(uri.toString(), text);
  const document = await vscode.workspace.openTextDocument(uri);
  await vscode.window.showTextDocument(document, { preview: false });
  return { ok: true, uri: uri.toString(), text };
}

/** @param {unknown} arg a command text, or { text } */
function wantedTextOf(arg) {
  if (typeof arg === "string") {
    return arg;
  }
  if (
    arg &&
    typeof arg === "object" &&
    typeof (/** @type {any} */ (arg).text) === "string"
  ) {
    return /** @type {any} */ (arg).text;
  }
  return null;
}

/**
 * FR-9: both command shapes act on the project they are run in, so neither is
 * typed into a terminal of the person's, whose folder is not known.
 * @param {string} folder the run's workspace folder
 */
function ownTerminal(folder) {
  const open = terminals.get(folder);
  if (open && open.exitStatus === undefined) {
    return open;
  }
  const created = vscode.window.createTerminal({
    name: C.TERMINAL_NAME,
    cwd: vscode.Uri.file(folder),
  });
  terminals.set(folder, created);
  return created;
}

/** @param {unknown} arg */
async function placeCommand(arg) {
  const picked = await pickRun();
  if (!picked.ok) {
    return picked;
  }
  const { run } = picked;
  const record = await getRecord(run);
  if (!record.ok) {
    return record;
  }
  const offered = placeableCommands(record.record, run.feature_id);
  const wanted = wantedTextOf(arg);
  if (offered.length === 0 || (wanted !== null && !offered.includes(wanted))) {
    return fail(C.REASONS.NOTHING_TO_PLACE, { offered });
  }
  let text = wanted;
  if (text === null) {
    const chosen = await vscode.window.showQuickPick(offered, {
      placeHolder: "Put a command in the terminal (it is typed, not run)",
      ignoreFocusOut: true,
    });
    if (!chosen) {
      return fail(C.REASONS.CANCELLED, { offered });
    }
    text = chosen;
  }
  const terminal = ownTerminal(run.folder);
  terminal.show();
  terminal.sendText(text, false);
  void vscode.window.showInformationMessage(placedMessage(terminal.name, text));
  return { ok: true, placed: text, terminal: terminal.name, offered };
}

/** @param {vscode.ExtensionContext} context */
function activate(context) {
  context.subscriptions.push(
    vscode.workspace.registerTextDocumentContentProvider(C.WAITS_FOR_SCHEME, {
      provideTextDocumentContent: (uri) =>
        documents.get(uri.toString()) ?? DOCUMENT_GONE,
    }),
    vscode.workspace.onDidCloseTextDocument((document) => {
      if (document.uri.scheme === C.WAITS_FOR_SCHEME) {
        documents.delete(document.uri.toString());
      }
    }),
    vscode.commands.registerCommand(C.COMMAND_OPEN_REVIEW_PAGE, openReviewPage),
    vscode.commands.registerCommand(C.COMMAND_OPEN_SPEC, openSpec),
    vscode.commands.registerCommand(C.COMMAND_OPEN_EVIDENCE, openEvidence),
    vscode.commands.registerCommand(C.COMMAND_SHOW_WAITS_FOR, showWaitsFor),
    vscode.commands.registerCommand(C.COMMAND_PLACE_COMMAND, placeCommand),
  );
}

function deactivate() {}

module.exports = { activate, deactivate };
