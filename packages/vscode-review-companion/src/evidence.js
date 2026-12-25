"use strict";

// FR-7: the record's evidence entries, each checked against the workspace.

const { REASONS } = require("./constants");
const { resolveInside } = require("./paths");

const STATE_OPENABLE = "openable";
const STATE_MISSING = "missing";
const STATE_REFUSED = "refused";

/**
 * @typedef {object} EvidenceItem
 * @property {string} id
 * @property {string} label
 * @property {string | null} path project-relative, as the record gives it (null when refused)
 * @property {string} state openable, missing or refused
 * @property {string | null} fsPath the real path to open, when openable
 */

/**
 * @param {any} record the review record
 * @param {string} folder the workspace folder's path
 * @returns {EvidenceItem[]}
 */
function evidenceItems(record, folder) {
  const entries =
    record && Array.isArray(record.evidence) ? record.evidence : [];
  /** @type {EvidenceItem[]} */
  const items = [];
  for (const entry of entries) {
    if (!entry || typeof entry !== "object" || typeof entry.id !== "string") {
      continue;
    }
    const label = typeof entry.label === "string" ? entry.label : entry.id;
    const resolved = resolveInside(folder, entry.path);
    if (!resolved.ok && resolved.reason === REASONS.PATH_REFUSED) {
      items.push({
        id: entry.id,
        label,
        path: null,
        state: STATE_REFUSED,
        fsPath: null,
      });
      continue;
    }
    if (entry.exists !== true || !resolved.ok) {
      items.push({
        id: entry.id,
        label,
        path: entry.path,
        state: STATE_MISSING,
        fsPath: null,
      });
      continue;
    }
    items.push({
      id: entry.id,
      label,
      path: entry.path,
      state: STATE_OPENABLE,
      fsPath: resolved.path,
    });
  }
  return items;
}

module.exports = {
  evidenceItems,
  STATE_OPENABLE,
  STATE_MISSING,
  STATE_REFUSED,
};
