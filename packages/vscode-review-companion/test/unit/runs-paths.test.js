"use strict";

// FR-2 (runs) and FR-3 (names and paths).

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs");
const path = require("path");
const { findRuns } = require("../../src/runs");
const { isPlainName, resolveInside } = require("../../src/paths");
const { tempDir, writeFile, writeState } = require("./helpers");

const LIVE = ".cct/auto-build";
const ARCHIVE = ".cct/auto-build-archive";

test("names: a plain segment passes; ../x, an absolute path, a leading dot, a space and empty do not", () => {
  for (const good of ["sample-greeting", "41001-532000001", "a_b.c", "x"]) {
    assert.equal(isPlainName(good), true, good);
  }
  for (const bad of [
    "../x",
    "/etc",
    ".hidden",
    "a b",
    "",
    "a/b",
    "a\\b",
    null,
    3,
  ]) {
    assert.equal(isPlainName(bad), false, String(bad));
  }
});

test("runs: one run in the live ledger", (t) => {
  const root = tempDir(t);
  writeState(root, `${LIVE}/feat`, {
    feature_id: "feat",
    attempt_id: "k-1",
    status: "parked",
  });
  const { runs, passedOver } = findRuns(root);
  assert.equal(passedOver, 0);
  assert.equal(runs.length, 1);
  const [run] = runs;
  assert.equal(run.feature_id, "feat");
  assert.equal(run.key, "k-1");
  assert.equal(run.status, "parked");
  assert.equal(run.ledger, `${LIVE}/feat`);
  assert.equal(run.folder, root);
  assert.match(run.updated, /^\d{4}-\d\d-\d\dT/);
});

test("runs: both ledger directories, several runs", (t) => {
  const root = tempDir(t);
  writeState(root, `${LIVE}/a`, {
    feature_id: "a",
    attempt_id: "k-a",
    status: "running",
  });
  writeState(root, `${LIVE}/b`, {
    feature_id: "b",
    attempt_id: "k-b",
    status: "completed",
  });
  writeState(root, `${ARCHIVE}/c`, {
    feature_id: "c",
    attempt_id: "k-c",
    status: "terminated",
  });
  const { runs, passedOver } = findRuns(root);
  assert.equal(passedOver, 0);
  assert.deepEqual(
    runs.map((r) => [r.ledger, r.key]),
    [
      [`${LIVE}/a`, "k-a"],
      [`${LIVE}/b`, "k-b"],
      [`${ARCHIVE}/c`, "k-c"],
    ],
  );
});

test("runs: no ledger at all is no run", (t) => {
  const root = tempDir(t);
  assert.deepEqual(findRuns(root), { runs: [], passedOver: 0 });
});

test("runs: an unreadable state, a state missing either value and a bad name are passed over and counted", (t) => {
  const root = tempDir(t);
  writeState(root, `${LIVE}/good`, { feature_id: "good", attempt_id: "k-g" });
  writeFile(root, `${LIVE}/broken/state.json`, "{ not json");
  fs.mkdirSync(path.join(root, LIVE, "empty"), { recursive: true });
  writeState(root, `${LIVE}/nofeature`, { attempt_id: "k-1" });
  writeState(root, `${LIVE}/noattempt`, { feature_id: "x" });
  writeState(root, `${LIVE}/dotdot`, { feature_id: "../x", attempt_id: "k-2" });
  writeState(root, `${LIVE}/absolute`, {
    feature_id: "/tmp/x",
    attempt_id: "k-3",
  });
  writeState(root, `${LIVE}/dot`, { feature_id: ".x", attempt_id: "k-4" });
  writeState(root, `${LIVE}/space`, { feature_id: "x", attempt_id: "k 5" });
  writeFile(root, `${LIVE}/array/state.json`, "[]");
  const { runs, passedOver } = findRuns(root);
  assert.deepEqual(
    runs.map((r) => r.key),
    ["k-g"],
  );
  assert.equal(passedOver, 9);
});

test("runs: a ledger directory that is a symlink leaving the workspace is passed over", (t) => {
  const root = tempDir(t);
  const outside = tempDir(t);
  writeState(outside, "evil", { feature_id: "evil", attempt_id: "k-e" });
  fs.mkdirSync(path.join(root, LIVE), { recursive: true });
  fs.symlinkSync(path.join(outside, "evil"), path.join(root, LIVE, "evil"));
  const { runs, passedOver } = findRuns(root);
  assert.equal(runs.length, 0);
  assert.equal(passedOver, 1);
});

test("paths: a fine path resolves to its real path inside the folder", (t) => {
  const root = tempDir(t);
  const file = writeFile(root, "specs/f/spec.md", "# spec");
  assert.deepEqual(resolveInside(root, "specs/f/spec.md"), {
    ok: true,
    path: file,
    relative: "specs/f/spec.md",
  });
});

test('paths: a ".." segment and an absolute path are refused', (t) => {
  const root = tempDir(t);
  writeFile(root, "specs/f/spec.md", "# spec");
  for (const bad of [
    "../x",
    "specs/../specs/f/spec.md",
    "/etc/hosts",
    "specs\\f",
    "",
    42,
  ]) {
    assert.deepEqual(
      resolveInside(root, bad),
      { ok: false, reason: "path_refused" },
      String(bad),
    );
  }
});

test("paths: a symlink inside the workspace that points outside it is refused", (t) => {
  const root = tempDir(t);
  const outside = tempDir(t);
  writeFile(outside, "secret.txt", "secret");
  fs.symlinkSync(path.join(outside, "secret.txt"), path.join(root, "link.txt"));
  assert.deepEqual(resolveInside(root, "link.txt"), {
    ok: false,
    reason: "path_refused",
  });
});

test("paths: a missing file is file_missing, with its project-relative path", (t) => {
  const root = tempDir(t);
  assert.deepEqual(resolveInside(root, "specs/none/spec.md"), {
    ok: false,
    reason: "file_missing",
    relative: "specs/none/spec.md",
  });
});
