"use strict";

// FR-8 (decision text), FR-9 (placeable commands) and FR-7 (evidence entries).

const test = require("node:test");
const assert = require("node:assert/strict");
const fs = require("fs");
const path = require("path");
const { decisionLines, placeableCommands } = require("../../src/decision");
const { evidenceItems } = require("../../src/evidence");
const {
  ENFORCEMENT_LINE,
  DECISION_SECTION_LINE,
} = require("../../src/constants");
const { sampleRecord, tempDir, writeFile } = require("./helpers");

const READ_AT = "2026-12-24T12:00:00.000Z";
const FEATURE = "sample-greeting";
const RESUME = `scripts/auto-build-loop.sh ${FEATURE} --resume`;
const WORDS_THE_EXTENSION_NEVER_USES = /approv|pass|gate/i;

function milestone() {
  const record = sampleRecord();
  record.decision = {
    ...record.decision,
    kind: "milestone",
    reason: "milestone_pause",
    detail: "paused after phase 2 for a milestone sign-off",
    phase: 2,
    at: "2026-12-20T10:00:00Z",
    escalations: [],
    signoff: {
      line: "approved-by: <name> <date>",
      file: `specs/${FEATURE}/automation-summary.md`,
    },
    resume_command: RESUME,
  };
  return record;
}

/** @param {string[]} [choices] @param {string} [command] */
function reviewBreaker(
  choices = ["approve", "reject", "retry"],
  command = "/review-decide",
) {
  const record = sampleRecord();
  record.decision.reason = "review_breaker";
  record.decision.escalations = [
    {
      ...record.decision.escalations[0],
      id: "esc-3",
      reason: "review_breaker",
      review_decide: { command, choices },
    },
  ];
  return record;
}

test("decision text: the sample record's text, line by line", () => {
  const record = sampleRecord();
  const esc = record.decision.escalations[0];
  assert.deepEqual(decisionLines(record, READ_AT), [
    ENFORCEMENT_LINE,
    "",
    "Feature: sample-greeting",
    "Run: 41001-532000001",
    `Read at: ${READ_AT} (this document is not refreshed)`,
    "",
    "Kind: parked",
    "Reason: test_failure",
    `Detail: ${record.decision.detail}`,
    "Phase: 3",
    "At: 2026-12-20T11:52:05Z",
    "",
    "Open escalation esc-2",
    "  Recorded actions, word for word:",
    `    ${esc.human_actions[0]}`,
    `    ${esc.human_actions[1]}`,
    "  The record says --resume can continue it: yes",
    "",
    DECISION_SECTION_LINE,
  ]);
});

test("decision text: a milestone variant has the sign-off line, its file and the resume command", () => {
  const lines = decisionLines(milestone(), READ_AT);
  assert.ok(lines.includes("Kind: milestone"));
  assert.ok(lines.includes("Sign-off line: approved-by: <name> <date>"));
  assert.ok(
    lines.includes(`It goes in: specs/${FEATURE}/automation-summary.md`),
  );
  assert.ok(lines.includes(`Resume command: ${RESUME}`));
  assert.equal(lines.at(-1), DECISION_SECTION_LINE);
});

test("decision text: a review-breaker variant lists the /review-decide choices", () => {
  const lines = decisionLines(reviewBreaker(), READ_AT);
  assert.ok(lines.includes("Open escalation esc-3"));
  assert.ok(lines.includes("  /review-decide choices: approve, reject, retry"));
});

test("decision text: a terminated variant says whether --resume can continue the run", () => {
  const record = sampleRecord();
  record.decision = {
    kind: "terminated",
    reason: "cost_cap",
    detail: "the cost cap was reached",
    phase: 3,
    at: "2026-12-20T12:00:00Z",
    escalations: [],
    signoff: null,
    resumable: false,
    resume_command: null,
  };
  const lines = decisionLines(record, READ_AT);
  assert.ok(lines.includes("Kind: terminated"));
  assert.ok(
    lines.includes("The record says --resume can continue the run: no"),
  );
  assert.ok(!lines.some((l) => l.startsWith("Resume command")));
});

test("decision text: no decision says nothing waits, with the status as recorded", () => {
  const record = sampleRecord();
  record.decision = null;
  record.run.status = "running";
  const lines = decisionLines(record, READ_AT);
  assert.equal(lines[0], ENFORCEMENT_LINE);
  assert.ok(
    lines.includes("The record names nothing that waits for a person."),
  );
  assert.ok(lines.includes("Status as recorded: running"));
  assert.ok(!lines.includes(DECISION_SECTION_LINE));
});

test("decision text: a value the record does not carry is left out, never filled in", () => {
  const record = sampleRecord();
  delete record.decision.detail;
  record.decision.phase = null;
  record.decision.at = null;
  record.decision.escalations[0].resumable = null;
  record.decision.escalations[0].human_actions = [];
  const lines = decisionLines(record, READ_AT);
  for (const prefix of [
    "Detail:",
    "Phase:",
    "At:",
    "  The record says",
    "  Recorded actions",
  ]) {
    assert.ok(!lines.some((l) => l.startsWith(prefix)), prefix);
  }
});

test("decision text: the extension's own lines never use approve, pass or gate", () => {
  for (const record of [
    sampleRecord(),
    { ...sampleRecord(), decision: null },
  ]) {
    const own = decisionLines(record, READ_AT).slice(1);
    for (const line of own) {
      assert.doesNotMatch(line, WORDS_THE_EXTENSION_NEVER_USES, line);
    }
  }
});

test("placeable: the two shapes", () => {
  assert.deepEqual(placeableCommands(reviewBreaker(), FEATURE), [
    "/review-decide approve",
    "/review-decide reject",
    "/review-decide retry",
  ]);
  assert.deepEqual(placeableCommands(milestone(), FEATURE), [RESUME]);
});

test("placeable: a fourth choice word is not offered", () => {
  assert.deepEqual(
    placeableCommands(reviewBreaker(["approve", "merge", "rm -rf"]), FEATURE),
    ["/review-decide approve"],
  );
});

test("placeable: a command other than /review-decide is not offered", () => {
  assert.deepEqual(
    placeableCommands(reviewBreaker(["approve"], "/other"), FEATURE),
    [],
  );
});

test("placeable: a resume command for another feature, or for a record of another feature, is not offered", () => {
  const record = milestone();
  record.decision.resume_command = "scripts/auto-build-loop.sh other --resume";
  assert.deepEqual(placeableCommands(record, FEATURE), []);
  assert.deepEqual(placeableCommands(milestone(), "other"), []);
  assert.deepEqual(placeableCommands(milestone(), "../x"), []);
});

test('placeable: a feature id starting with "-" is not offered for the resume command', () => {
  // The driver script would read it as an option, not as a feature id.
  for (const id of ["--help", "-x"]) {
    const record = milestone();
    record.feature_id = id;
    record.decision.resume_command = `scripts/auto-build-loop.sh ${id} --resume`;
    assert.deepEqual(placeableCommands(record, id), [], id);
  }
});

test('placeable: a resume command carrying a ";" is not offered (SC-5)', () => {
  const record = milestone();
  record.decision.resume_command = `${RESUME}; touch x`;
  assert.deepEqual(placeableCommands(record, FEATURE), []);
});

test("placeable: none from the sample's record or from no decision", () => {
  assert.deepEqual(placeableCommands(sampleRecord(), FEATURE), []);
  assert.deepEqual(
    placeableCommands({ ...sampleRecord(), decision: null }, FEATURE),
    [],
  );
});

test("evidence: entries that exist, entries marked absent, a file that is gone, and paths leaving the workspace", (t) => {
  const root = tempDir(t);
  const log = writeFile(root, ".cct/auto-build/f/phase-1/test-1.log", "ok\n");
  const outside = tempDir(t);
  writeFile(outside, "secret.txt", "secret");
  fs.mkdirSync(path.join(root, "specs"), { recursive: true });
  fs.symlinkSync(
    path.join(outside, "secret.txt"),
    path.join(root, "specs", "link.txt"),
  );
  const record = {
    evidence: [
      {
        id: "there",
        label: "Phase 1: test-1.log",
        path: ".cct/auto-build/f/phase-1/test-1.log",
        exists: true,
      },
      {
        id: "absent",
        label: "Ledger: triage-report.md",
        path: ".cct/auto-build/f/triage-report.md",
        exists: false,
      },
      {
        id: "gone",
        label: "Ledger: run-report.md",
        path: ".cct/auto-build/f/run-report.md",
        exists: true,
      },
      {
        id: "dotdot",
        label: "Hostile",
        path: "../../etc/passwd",
        exists: true,
      },
      { id: "absolute", label: "Hostile", path: "/etc/passwd", exists: true },
      { id: "symlink", label: "Hostile", path: "specs/link.txt", exists: true },
    ],
  };
  const items = evidenceItems(record, root);
  assert.deepEqual(
    items.map((i) => [i.id, i.state]),
    [
      ["there", "openable"],
      ["absent", "missing"],
      ["gone", "missing"],
      ["dotdot", "refused"],
      ["absolute", "refused"],
      ["symlink", "refused"],
    ],
  );
  assert.equal(items[0].fsPath, log);
  assert.equal(items[1].path, ".cct/auto-build/f/triage-report.md");
  assert.ok(items.slice(1).every((i) => i.fsPath === null));
  assert.ok(items.slice(3).every((i) => i.path === null));
});
