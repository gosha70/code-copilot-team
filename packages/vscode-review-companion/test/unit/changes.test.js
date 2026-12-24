"use strict";

// FR-18: the changed files of the record's phases, what may be opened, and
// what the person is told when nothing can be.

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs");
const path = require("path");
const {
  changedFilePhases,
  changedFileRows,
  findChangedFile,
  noChangedFiles,
} = require("../../src/changes");
const { messageFor } = require("../../src/messages");
const C = require("../../src/constants");
const { sampleRecord, tempDir, writeFile } = require("./helpers");
const { editor, openWorkspace } = require("./editor");

/** @param {any} t */
function workspace(t) {
  const root = tempDir(t);
  const outside = tempDir(t);
  writeFile(outside, "secret.txt", "secret");
  writeFile(root, "src/app.py", "print()\n");
  writeFile(root, "src/back.py", "print()\n");
  fs.symlinkSync(path.join(outside, "secret.txt"), path.join(root, "link.txt"));
  return root;
}

function record() {
  return {
    phases: [
      {
        n: 1,
        title: "US1: Greet",
        changed_files: [
          { status: "A", path: "src/app.py", spec: false },
          { status: "D", path: "src/back.py", spec: false },
          { status: "D", path: "src/old.py", spec: false },
          { status: "M", path: "src/gone.py", spec: false },
        ],
        changed_files_reason: null,
      },
      {
        n: 2,
        title: "US2: More",
        changed_files: [
          { status: "M", path: "src/app.py", spec: false },
          { status: "A", path: "src/back.py", spec: false },
          { status: "M", path: "../../etc/passwd", spec: false },
          { status: "M", path: "/etc/passwd", spec: false },
          { status: "M", path: "link.txt", spec: false },
          "not an entry",
          { status: "M" },
        ],
        changed_files_reason: null,
      },
      {
        n: 3,
        title: null,
        changed_files: null,
        changed_files_reason: "no commit was recorded after the phase's base",
      },
    ],
  };
}

test("changed files: by phase, each openable, missing, deleted or refused", (t) => {
  const root = workspace(t);
  const phases = changedFilePhases(record(), root);
  assert.deepEqual(
    phases.map((p) => [p.title, p.reason, p.items.map((i) => i.state)]),
    [
      [
        "Phase 1: US1: Greet",
        null,
        ["openable", "deleted", "deleted", "missing"],
      ],
      [
        "Phase 2: US2: More",
        null,
        ["openable", "openable", "refused", "refused", "refused"],
      ],
      ["Phase 3", "no commit was recorded after the phase's base", []],
    ],
  );
  assert.equal(phases[0].items[0].fsPath, path.join(root, "src/app.py"));
  for (const item of phases.flatMap((p) => p.items)) {
    assert.equal(item.fsPath !== null, item.state === "openable");
    assert.equal(item.path === null, item.state === "refused");
  }
});

test("changed files: a path given as an argument is the newest phase's entry, and an unlisted one is none", (t) => {
  const phases = changedFilePhases(record(), workspace(t));
  // Phase 1 deleted it and phase 2 put it back: the newest entry says what holds.
  const back = findChangedFile(phases, "src/back.py");
  assert.equal(back?.state, "openable");
  assert.equal(findChangedFile(phases, "src/old.py")?.state, "deleted");
  assert.equal(findChangedFile(phases, "../../etc/passwd")?.state, "refused");
  assert.equal(findChangedFile(phases, "src/other.py"), null);
});

test("changed files: the pick is grouped by phase, says what cannot be opened, and echoes no refused path", (t) => {
  const rows = changedFileRows(changedFilePhases(record(), workspace(t)));
  assert.deepEqual(
    rows.map((r) => [r.label, r.description ?? null]),
    [
      ["Phase 1: US1: Greet", null],
      ["src/app.py", "A"],
      ["src/back.py", "deleted by this phase"],
      ["src/old.py", "deleted by this phase"],
      ["src/gone.py", "M, not in the workspace"],
      ["Phase 2: US2: More", null],
      ["src/app.py", "M"],
      ["src/back.py", "A"],
      ["a refused path", "refused: leads outside the workspace"],
      ["a refused path", "refused: leads outside the workspace"],
      ["a refused path", "refused: leads outside the workspace"],
      ["Phase 3", null],
      [
        "changed files not known",
        "no commit was recorded after the phase's base",
      ],
    ],
  );
  assert.deepEqual(
    rows.filter((r) => r.separator).map((r) => r.label),
    ["Phase 1: US1: Greet", "Phase 2: US2: More", "Phase 3"],
  );
});

test("changed files: the sample's record has none, and the message says each phase's recorded reason", (t) => {
  const phases = changedFilePhases(sampleRecord(), tempDir(t));
  assert.ok(phases.every((p) => p.items.length === 0));
  const message = String(messageFor("no_changed_files", noChangedFiles(phases)));
  assert.match(message, /lists no changed files/);
  assert.match(
    message,
    /Phase 1: the project directory is not a git work tree/,
  );
  assert.match(
    message,
    /Phase 3: no commit was recorded after the phase's base/,
  );
});

test("changed files: phases that changed nothing, no phases, and a phase with no reason", (t) => {
  const root = tempDir(t);
  for (const phases of [
    undefined,
    [],
    [{ n: 1, title: "x", changed_files: [] }],
  ]) {
    const found = changedFilePhases({ phases }, root);
    assert.deepEqual(noChangedFiles(found), { why: [] });
    assert.match(
      String(messageFor("no_changed_files", noChangedFiles(found))),
      /lists no changed files\.$/,
    );
  }
  const [unknown] = changedFilePhases({ phases: [{ n: 1 }] }, root);
  assert.equal(unknown.reason, "the record gives no reason");
});

test("changed files: the messages for a deleted file, a file that is gone and a file that is not text", () => {
  assert.match(
    String(
      messageFor("file_missing", {
        relative: "src/old.py",
        deletedBy: "Phase 1: US1: Greet",
      }),
    ),
    /src\/old\.py was deleted by the run \(Phase 1: US1: Greet\)/,
  );
  assert.match(
    String(messageFor("file_missing", { relative: "src/gone.py" })),
    /src\/gone\.py is not in the workspace/,
  );
  assert.match(
    String(messageFor("file_not_text", { relative: "logo.png" })),
    /logo\.png .*as text/,
  );
});

test("messages: text from a record cannot put a link in a message", () => {
  // The editor renders [label](command:...) in a message as a link that runs
  // the command when clicked.
  const hostile = "[x](command:workbench.action.quit)";
  for (const message of [
    messageFor("file_missing", { relative: hostile }),
    messageFor("no_changed_files", { why: [`Phase 1: ${hostile}`] }),
  ]) {
    assert.doesNotMatch(String(message), /\]\(/);
  }
});

/** @param {any} [arg] */
function openChangedFile(arg) {
  const handler = editor.commands.get(C.COMMAND_OPEN_CHANGED_FILE);
  assert.ok(handler);
  return handler(arg);
}

test("command: the picked row is opened, or its message says why it cannot be", async (t) => {
  const folder = await openWorkspace(t, {
    ...sampleRecord(),
    phases: record().phases,
  });
  t.after(() => {
    editor.pick = (items) => items[0];
  });
  const file = writeFile(folder, "src/app.py", "print()\n");
  /** @param {string} label */
  const pick = (label) => {
    editor.pick = (rows) => rows.find((r) => r.label === label);
  };
  pick("src/app.py");
  assert.deepEqual(await openChangedFile(), {
    ok: true,
    path: file,
    relative: "src/app.py",
  });
  assert.deepEqual(editor.shown, [file]);
  /** @type {[string, string, RegExp][]} */
  const cases = [
    ["src/old.py", "file_missing", /src\/old\.py was deleted by the run/],
    ["src/gone.py", "file_missing", /src\/gone\.py is not in the workspace/],
    ["a refused path", "path_refused", /was refused/],
    [
      "changed files not known",
      "no_changed_files",
      /Phase 3: no commit was recorded/,
    ],
  ];
  for (const [label, reason, message] of cases) {
    pick(label);
    const result = await openChangedFile();
    assert.equal(result.ok, false, label);
    assert.equal(result.reason, reason, label);
    assert.match(String(editor.problems.at(-1)), message);
  }
  assert.doesNotMatch(editor.problems.join("\n"), /etc\/passwd/);
  const told = editor.problems.length;
  editor.pick = () => undefined;
  assert.equal((await openChangedFile()).reason, "cancelled");
  assert.equal(editor.problems.length, told);
  assert.deepEqual(editor.shown, [file], "nothing else was opened");
});

test("command: a run whose changed files are not known shows no pick", async (t) => {
  await openWorkspace(t, sampleRecord());
  t.after(() => {
    editor.pick = (items) => items[0];
  });
  editor.pick = () => assert.fail("a pick was shown");
  assert.equal((await openChangedFile()).reason, "no_changed_files");
  assert.match(editor.problems[0], /is not a git work tree/);
});
