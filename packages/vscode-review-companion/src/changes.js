"use strict";

// FR-18: the changed files of the record's phases, each checked against the
// workspace. The list is the record's own; the extension asks git nothing.

const { REASONS } = require("./constants");
const { resolveInside } = require("./paths");
const {
  STATE_OPENABLE,
  STATE_MISSING,
  STATE_REFUSED,
} = require("./evidence");

const STATE_DELETED = "deleted";
const STATUS_DELETED = "D";

/**
 * @typedef {object} ChangedFileItem
 * @property {string} status git's status letter, as the record gives it
 * @property {string} recorded the path as the record gives it, to find an entry by; never shown
 * @property {string | null} path project-relative (null when refused)
 * @property {string} state openable, missing, deleted or refused
 * @property {string | null} fsPath the real path to open, when openable
 * @property {string} phase the title of the phase that lists it
 */

/**
 * @typedef {object} ChangedFilePhase
 * @property {string} name "Phase 1"
 * @property {string} title the name and the phase's own title
 * @property {string | null} reason why the changed files are not known, or null when they are
 * @property {ChangedFileItem[]} items
 */

/**
 * @param {any} entry
 * @param {string} folder
 * @param {string} phase
 * @returns {ChangedFileItem}
 */
function changedFileItem(entry, folder, phase) {
  const status = typeof entry.status === "string" ? entry.status : "";
  const recorded = entry.path;
  const resolved = resolveInside(folder, recorded);
  if (!resolved.ok && resolved.reason === REASONS.PATH_REFUSED) {
    return {
      status,
      recorded,
      path: null,
      state: STATE_REFUSED,
      fsPath: null,
      phase,
    };
  }
  if (status === STATUS_DELETED) {
    // Also when a file is there now: it is not the one this phase left.
    return {
      status,
      recorded,
      path: recorded,
      state: STATE_DELETED,
      fsPath: null,
      phase,
    };
  }
  return {
    status,
    recorded,
    path: recorded,
    state: resolved.ok ? STATE_OPENABLE : STATE_MISSING,
    fsPath: resolved.ok ? resolved.path : null,
    phase,
  };
}

/**
 * @param {any} record the review record
 * @param {string} folder the workspace folder's path
 * @returns {ChangedFilePhase[]} in the record's order
 */
function changedFilePhases(record, folder) {
  const phases = record && Array.isArray(record.phases) ? record.phases : [];
  return phases
    .filter((/** @type {any} */ p) => p && typeof p === "object")
    .map((/** @type {any} */ p) => {
      const name = `Phase ${typeof p.n === "number" ? p.n : "?"}`;
      const title =
        typeof p.title === "string" && p.title !== ""
          ? `${name}: ${p.title}`
          : name;
      if (!Array.isArray(p.changed_files)) {
        const reason =
          typeof p.changed_files_reason === "string"
            ? p.changed_files_reason
            : "the record gives no reason";
        return { name, title, reason, items: [] };
      }
      return {
        name,
        title,
        reason: null,
        items: p.changed_files
          .filter((/** @type {any} */ e) => e && typeof e.path === "string")
          .map((/** @type {any} */ e) => changedFileItem(e, folder, title)),
      };
    });
}

/**
 * The newest phase's entry for a path: what a later phase did to it holds.
 * @param {ChangedFilePhase[]} phases
 * @param {string} wanted a project-relative path, as the record gives it
 * @returns {ChangedFileItem | null}
 */
function findChangedFile(phases, wanted) {
  const entries = phases
    .flatMap((p) => p.items)
    .filter((i) => i.recorded === wanted);
  return entries.at(-1) ?? null;
}

/**
 * What to say when no phase lists a changed file.
 * @param {ChangedFilePhase[]} phases
 */
function noChangedFiles(phases) {
  return {
    why: phases
      .filter((p) => p.reason !== null)
      .map((p) => `${p.name}: ${p.reason}`),
  };
}

/** @param {ChangedFileItem} item */
function describe(item) {
  switch (item.state) {
    case STATE_REFUSED:
      return "refused: leads outside the workspace";
    case STATE_DELETED:
      return "deleted by this phase";
    case STATE_MISSING:
      return `${item.status}, not in the workspace`;
    default:
      return item.status;
  }
}

/**
 * The rows of the pick, grouped by phase as the page groups them.
 * @param {ChangedFilePhase[]} phases
 * @returns {{ label: string, description?: string, separator?: true, item?: ChangedFileItem, unknown?: ChangedFilePhase }[]}
 */
function changedFileRows(phases) {
  return phases
    .filter((p) => p.reason !== null || p.items.length > 0)
    .flatMap((p) => [
      { label: p.title, separator: /** @type {const} */ (true) },
      ...(p.reason !== null
        ? [
            {
              label: "changed files not known",
              description: p.reason,
              unknown: p,
            },
          ]
        : p.items.map((item) => ({
            label: item.path ?? "a refused path",
            description: describe(item),
            item,
          }))),
    ]);
}

module.exports = {
  changedFilePhases,
  changedFileRows,
  findChangedFile,
  noChangedFiles,
  STATE_DELETED,
};
