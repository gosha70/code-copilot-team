"use strict";

// FR-8: what the run waits for, as text. FR-9: the command texts that may be
// put in a terminal. Both read only the record; neither derives a state.

const {
  ENFORCEMENT_LINE,
  DECISION_SECTION_LINE,
  ARCHIVED_RUN_LINES,
  REVIEW_DECIDE_COMMAND,
  REVIEW_DECIDE_CHOICES,
  RESUME_COMMAND_SCRIPT,
  RESUME_FLAG,
} = require("./constants");
const { isPlainName } = require("./paths");

/** @param {unknown} value */
function present(value) {
  return value !== null && value !== undefined && value !== "";
}

/**
 * @param {string[]} lines
 * @param {string} label
 * @param {unknown} value
 * @param {string} [indent]
 */
function addField(lines, label, value, indent = "") {
  if (
    present(value) &&
    (typeof value === "string" || typeof value === "number")
  ) {
    lines.push(`${indent}${label}: ${value}`);
  }
}

/** @param {unknown} value */
function yesNo(value) {
  return value === true ? "yes" : value === false ? "no" : null;
}

/**
 * @param {any} record the review record
 * @param {string} readAt when the record was read (ISO)
 * @param {boolean} [archived] leave out what would act on the project's current run
 * @returns {string[]}
 */
function decisionLines(record, readAt, archived = false) {
  const lines = [ENFORCEMENT_LINE, ""];
  addField(lines, "Feature", record.feature_id);
  addField(lines, "Run", record.key);
  lines.push(`Read at: ${readAt} (this document is not refreshed)`);
  lines.push("");
  if (archived) {
    lines.push(...ARCHIVED_RUN_LINES, "");
  }
  const decision = record.decision;
  if (!decision || typeof decision !== "object") {
    const status =
      record.run && typeof record.run.status === "string"
        ? record.run.status
        : null;
    lines.push("The record names nothing that waits for a person.");
    if (status) {
      lines.push(`Status as recorded: ${status}`);
    }
    return lines;
  }
  addField(lines, "Kind", decision.kind);
  addField(lines, "Reason", decision.reason);
  addField(lines, "Detail", decision.detail);
  addField(lines, "Phase", decision.phase);
  addField(lines, "At", decision.at);
  const escalations = Array.isArray(decision.escalations)
    ? decision.escalations
    : [];
  for (const esc of escalations) {
    if (!esc || typeof esc !== "object") {
      continue;
    }
    lines.push("");
    lines.push(
      present(esc.id) && typeof esc.id === "string"
        ? `Open escalation ${esc.id}`
        : "Open escalation",
    );
    const actions = Array.isArray(esc.human_actions)
      ? esc.human_actions.filter((a) => typeof a === "string")
      : [];
    if (actions.length > 0) {
      lines.push("  Recorded actions, word for word:");
      for (const action of actions) {
        lines.push(`    ${action}`);
      }
    }
    if (archived) {
      continue;
    }
    const resumable = yesNo(esc.resumable);
    if (resumable) {
      lines.push(
        `  The record says ${RESUME_FLAG} can continue it: ${resumable}`,
      );
    }
    const choices = reviewDecideChoices(esc);
    if (choices.length > 0) {
      lines.push(`  ${REVIEW_DECIDE_COMMAND} choices: ${choices.join(", ")}`);
    }
  }
  if (archived) {
    return lines;
  }
  const signoff = decision.signoff;
  if (
    signoff &&
    typeof signoff === "object" &&
    (present(signoff.line) || present(signoff.file))
  ) {
    lines.push("");
    addField(lines, "Sign-off line", signoff.line);
    addField(lines, "It goes in", signoff.file);
  }
  const resumable = yesNo(decision.resumable);
  if (present(decision.resume_command) || resumable) {
    lines.push("");
    addField(lines, "Resume command", decision.resume_command);
    if (resumable) {
      lines.push(
        `The record says ${RESUME_FLAG} can continue the run: ${resumable}`,
      );
    }
  }
  lines.push("");
  lines.push(DECISION_SECTION_LINE);
  return lines;
}

/**
 * The /review-decide choices an escalation's record carries, of the three known ones.
 * @param {any} esc
 * @returns {string[]}
 */
function reviewDecideChoices(esc) {
  const rd = esc && esc.review_decide;
  if (
    !rd ||
    typeof rd !== "object" ||
    rd.command !== REVIEW_DECIDE_COMMAND ||
    !Array.isArray(rd.choices)
  ) {
    return [];
  }
  return REVIEW_DECIDE_CHOICES.filter((choice) => rd.choices.includes(choice));
}

/**
 * FR-9: only texts of two exact shapes, built from what the record carries.
 * @param {any} record the review record
 * @param {string} featureId the run's own feature id (from the ledger)
 * @returns {string[]}
 */
function placeableCommands(record, featureId) {
  /** @type {string[]} */
  const out = [];
  const decision = record && record.decision;
  if (!decision || typeof decision !== "object") {
    return out;
  }
  const escalations = Array.isArray(decision.escalations)
    ? decision.escalations
    : [];
  for (const esc of escalations) {
    for (const choice of reviewDecideChoices(esc)) {
      const text = `${REVIEW_DECIDE_COMMAND} ${choice}`;
      if (!out.includes(text)) {
        out.push(text);
      }
    }
  }
  // An id starting with "-" is a plain name, but the script would read it as
  // an option.
  if (
    isPlainName(featureId) &&
    !featureId.startsWith("-") &&
    record.feature_id === featureId
  ) {
    const expected = `${RESUME_COMMAND_SCRIPT} ${featureId} ${RESUME_FLAG}`;
    if (decision.resume_command === expected && !out.includes(expected)) {
      out.push(expected);
    }
  }
  return out;
}

module.exports = { decisionLines, placeableCommands, reviewDecideChoices };
