"use strict";

// FR-3: a name from a file is never trusted as a path.

const fs = require("fs");
const path = require("path");
const { NAME_PATTERN, REASONS } = require("./constants");

/**
 * A feature id or run key is used only when it is one plain path segment.
 * @param {unknown} value
 * @returns {value is string}
 */
function isPlainName(value) {
  return typeof value === "string" && NAME_PATTERN.test(value);
}

/**
 * Resolve a project-relative path inside a workspace folder.
 * Refused: not a string, empty, absolute, a backslash, or any '..' segment;
 * a real path outside the folder's real path. Missing: the file is not there.
 * @param {string} folder the workspace folder's path
 * @param {unknown} relative a project-relative path, '/'-separated
 * @returns {{ ok: true, path: string, relative: string } | { ok: false, reason: string, relative?: string }}
 */
function resolveInside(folder, relative) {
  if (
    typeof relative !== "string" ||
    relative === "" ||
    relative.includes("\0") ||
    relative.includes("\\")
  ) {
    return { ok: false, reason: REASONS.PATH_REFUSED };
  }
  if (path.isAbsolute(relative) || path.posix.isAbsolute(relative)) {
    return { ok: false, reason: REASONS.PATH_REFUSED };
  }
  const segments = relative.split("/");
  if (segments.some((s) => s === "..")) {
    return { ok: false, reason: REASONS.PATH_REFUSED };
  }
  let root;
  try {
    root = fs.realpathSync(folder);
  } catch {
    return { ok: false, reason: REASONS.FILE_MISSING, relative };
  }
  const joined = path.join(root, ...segments);
  let real;
  try {
    real = fs.realpathSync(joined);
  } catch {
    return { ok: false, reason: REASONS.FILE_MISSING, relative };
  }
  if (real !== root && !real.startsWith(root + path.sep)) {
    return { ok: false, reason: REASONS.PATH_REFUSED };
  }
  let stat;
  try {
    stat = fs.statSync(real);
  } catch {
    return { ok: false, reason: REASONS.FILE_MISSING, relative };
  }
  if (!stat.isFile()) {
    return { ok: false, reason: REASONS.FILE_MISSING, relative };
  }
  return { ok: true, path: real, relative };
}

module.exports = { isPlainName, resolveInside };
