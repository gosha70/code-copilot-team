"use strict";

// FR-8 and FR-9 for a run in the archive: /review-decide, --resume and a
// sign-off line act on the project's current run, so none is offered for an
// archived one. The real command handlers run against the stand-in editor.

const test = require("node:test");
const assert = require("node:assert/strict");
const C = require("../../src/constants");
const { sampleRecord, writeState, writeFile } = require("./helpers");
const { editor, openWorkspace } = require("./editor");

const LIVE_DIR = ".cct/auto-build";
const ARCHIVE_DIR = ".cct/auto-build-archive";
const DECIDE = "/review-decide approve";

/** @param {string} [feature] a record that offers every command and a sign-off line */
function record(feature) {
  const sample = sampleRecord();
  sample.feature_id = feature ?? sample.feature_id;
  const resume = `scripts/auto-build-loop.sh ${sample.feature_id} --resume`;
  sample.decision.resumable = true;
  sample.decision.resume_command = resume;
  sample.decision.signoff = {
    line: "approved-by: <name> <date>",
    file: `specs/${sample.feature_id}/automation-summary.md`,
  };
  sample.decision.escalations[0].review_decide = {
    command: "/review-decide",
    choices: ["approve", "reject", "retry"],
  };
  return { sample, resume };
}

/**
 * A workspace with a live and an archived run of the same feature.
 * @param {import('node:test').TestContext} t
 */
async function liveAndArchived(t) {
  const { sample, resume } = record();
  const folder = await openWorkspace(t, sample);
  writeState(folder, `${ARCHIVE_DIR}/${sample.feature_id}`, {
    feature_id: sample.feature_id,
    attempt_id: sample.key,
    status: "parked",
  });
  t.after(() => {
    editor.pick = (items) => items[0];
  });
  return { sample, resume, folder };
}

/** @param {string} dir pick the run whose ledger is directly under this directory */
function pickRunOf(dir) {
  editor.pick = (items) =>
    items.find(
      (i) => i.run && i.run.ledger === `${dir}/${i.run.feature_id}`,
    ) ?? items[0];
}

/** @param {string} id @param {unknown} [arg] */
async function run(id, arg) {
  const handler = editor.commands.get(id);
  assert.ok(handler);
  return handler(arg);
}

test("archived run: no command is offered or typed, and the message says why; the live run of the same feature keeps its commands", async (t) => {
  const { resume } = await liveAndArchived(t);
  pickRunOf(ARCHIVE_DIR);
  for (const text of [undefined, DECIDE, resume]) {
    const refused = await run(C.COMMAND_PLACE_COMMAND, text);
    assert.equal(refused.ok, false, JSON.stringify(refused));
    assert.equal(refused.reason, "nothing_to_place");
    assert.deepEqual(refused.offered, []);
  }
  assert.deepEqual(editor.terminals, []);
  assert.equal(editor.problems.length, 3);
  for (const message of editor.problems) {
    assert.match(message, /this run is archived/);
    assert.match(message, /act on the project's current run/);
    assert.ok(message.includes(`${ARCHIVE_DIR}/`));
  }
  pickRunOf(LIVE_DIR);
  for (const text of [DECIDE, resume]) {
    const placed = await run(C.COMMAND_PLACE_COMMAND, text);
    assert.equal(placed.ok, true, JSON.stringify(placed));
    assert.equal(placed.placed, text);
  }
});

test("archived run: the decision text says so and leaves out the commands and the sign-off line; the live run's has them", async (t) => {
  const { sample, resume } = await liveAndArchived(t);
  pickRunOf(ARCHIVE_DIR);
  const archived = await run(C.COMMAND_SHOW_WAITS_FOR);
  assert.equal(archived.ok, true, JSON.stringify(archived));
  assert.match(archived.text, /This run is archived/);
  assert.match(archived.text, /act on the project's current run/);
  for (const absent of [
    "/review-decide choices",
    "Resume command",
    "The record says --resume",
    "Sign-off line",
    "It goes in",
    C.DECISION_SECTION_LINE,
  ]) {
    assert.ok(!archived.text.includes(absent), `the text has "${absent}"`);
  }
  // What the driver recorded stays readable, word for word.
  assert.ok(archived.text.includes(`Reason: ${sample.decision.reason}`));
  for (const action of sample.decision.escalations[0].human_actions) {
    assert.ok(archived.text.includes(action));
  }
  pickRunOf(LIVE_DIR);
  const live = await run(C.COMMAND_SHOW_WAITS_FOR);
  assert.doesNotMatch(live.text, /archived/);
  assert.ok(live.text.includes(`Resume command: ${resume}`));
  assert.ok(live.text.includes("/review-decide choices: approve"));
  assert.ok(live.text.includes("Sign-off line: "));
});

test("archived run: its spec and evidence still open", async (t) => {
  const { sample, folder } = await liveAndArchived(t);
  const spec = `specs/${sample.feature_id}/spec.md`;
  writeFile(folder, spec, "# spec\n");
  const entry = sample.evidence.find(
    (/** @type {any} */ e) => e.exists && e.path !== spec,
  );
  writeFile(folder, entry.path, "evidence\n");
  pickRunOf(ARCHIVE_DIR);
  const opened = await run(C.COMMAND_OPEN_SPEC);
  assert.equal(opened.relative, spec, JSON.stringify(opened));
  const evidence = await run(C.COMMAND_OPEN_EVIDENCE, entry.id);
  assert.equal(evidence.relative, entry.path, JSON.stringify(evidence));
});

for (const feature of ["auto-build-archive", "cct-auto-build-archive-x"]) {
  test(`archived run: a live run of a feature named ${feature} is not archived`, async (t) => {
    const { sample, resume } = record(feature);
    await openWorkspace(t, sample);
    const placed = await run(C.COMMAND_PLACE_COMMAND, resume);
    assert.equal(placed.ok, true, JSON.stringify(placed));
    const shown = await run(C.COMMAND_SHOW_WAITS_FOR);
    assert.doesNotMatch(shown.text, /This run is archived/);
  });
}
