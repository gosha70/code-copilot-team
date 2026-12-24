"use strict";

// Small ledgers and records for the unit tests, written to a temporary
// directory that each test removes again.

const fs = require("fs");
const os = require("os");
const path = require("path");

const PACKAGE_DIR = path.resolve(__dirname, "..", "..");
const SAMPLE_RECORD_FILE = path.resolve(
  PACKAGE_DIR,
  "..",
  "..",
  "scripts",
  "session_analytics",
  "tests",
  "fixtures",
  "review_view",
  "expected-review.json",
);

/**
 * @param {import('node:test').TestContext} t
 * @returns {string} the real path of a fresh temporary directory
 */
function tempDir(t) {
  const dir = fs.realpathSync(
    fs.mkdtempSync(path.join(os.tmpdir(), "cct-review-unit-")),
  );
  t.after(() => fs.rmSync(dir, { recursive: true, force: true }));
  return dir;
}

/**
 * @param {string} root
 * @param {string} relative
 * @param {string} text
 */
function writeFile(root, relative, text) {
  const file = path.join(root, ...relative.split("/"));
  fs.mkdirSync(path.dirname(file), { recursive: true });
  fs.writeFileSync(file, text);
  return file;
}

/**
 * @param {string} root
 * @param {string} ledger project-relative ledger directory
 * @param {Record<string, any>} state
 */
function writeState(root, ledger, state) {
  return writeFile(root, `${ledger}/state.json`, JSON.stringify(state));
}

function sampleRecord() {
  return JSON.parse(fs.readFileSync(SAMPLE_RECORD_FILE, "utf8"));
}

module.exports = {
  PACKAGE_DIR,
  SAMPLE_RECORD_FILE,
  tempDir,
  writeFile,
  writeState,
  sampleRecord,
};
