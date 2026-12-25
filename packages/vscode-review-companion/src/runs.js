"use strict";

// FR-2: the runs of a workspace folder, read from its auto-build ledger.

const fs = require("fs");
const path = require("path");
const { ARCHIVE_LEDGER_DIR, LEDGER_DIRS, STATE_FILE } = require("./constants");
const { isPlainName, resolveInside } = require("./paths");

/**
 * @typedef {object} WorkspaceRun
 * @property {string} folder the workspace folder's path
 * @property {string} ledger project-relative ledger directory
 * @property {string} feature_id
 * @property {string} key the run key (the state's attempt_id)
 * @property {string | null} status the ledger's own status word
 * @property {string} updated the time state.json was last written (ISO)
 */

/**
 * @param {string} folder
 * @returns {{ runs: WorkspaceRun[], passedOver: number }}
 */
function findRuns(folder) {
  /** @type {WorkspaceRun[]} */
  const runs = [];
  let passedOver = 0;
  for (const ledgerDir of LEDGER_DIRS) {
    let entries;
    try {
      entries = fs.readdirSync(path.join(folder, ...ledgerDir.split("/")), {
        withFileTypes: true,
      });
    } catch {
      continue;
    }
    entries.sort((a, b) => a.name.localeCompare(b.name));
    for (const entry of entries) {
      // A symbolic link is read like a directory; FR-3 refuses it when its
      // real path leaves the workspace folder, and it is then passed over.
      if (!entry.isDirectory() && !entry.isSymbolicLink()) {
        continue;
      }
      const run = readRun(folder, `${ledgerDir}/${entry.name}`);
      if (run) {
        runs.push(run);
      } else {
        passedOver += 1;
      }
    }
  }
  return { runs, passedOver };
}

/**
 * @param {string} folder
 * @param {string} ledger
 * @returns {WorkspaceRun | null}
 */
function readRun(folder, ledger) {
  const state = resolveInside(folder, `${ledger}/${STATE_FILE}`);
  if (!state.ok) {
    return null;
  }
  let parsed;
  let mtime;
  try {
    parsed = JSON.parse(fs.readFileSync(state.path, "utf8"));
    mtime = fs.statSync(state.path).mtime;
  } catch {
    return null;
  }
  if (!parsed || typeof parsed !== "object" || Array.isArray(parsed)) {
    return null;
  }
  if (!isPlainName(parsed.feature_id) || !isPlainName(parsed.attempt_id)) {
    return null;
  }
  return {
    folder,
    ledger,
    feature_id: parsed.feature_id,
    key: parsed.attempt_id,
    status: typeof parsed.status === "string" ? parsed.status : null,
    updated: mtime.toISOString(),
  };
}

/**
 * Whether a person moved the run's ledger to the archive.
 * @param {WorkspaceRun} run
 */
function isArchived(run) {
  return run.ledger.startsWith(`${ARCHIVE_LEDGER_DIR}/`);
}

module.exports = { findRuns, isArchived };
