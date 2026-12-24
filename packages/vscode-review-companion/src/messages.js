"use strict";

// FR-11: one message per reason. No message says the extension approves,
// passes or gates anything.

const {
  REASONS,
  LEDGER_DIRS,
  SERVE_COMMAND,
  AUTO_BUILD_ROOT_ENV,
  CCT_DIR,
  CONFIG_SECTION,
  REVIEW_DECIDE_COMMAND,
} = require("./constants");

const PREFIX = "CCT Review: ";

/**
 * @param {string} reason
 * @param {Record<string, any>} [detail]
 * @returns {string | null} null when the person is told nothing
 */
function messageFor(reason, detail = {}) {
  switch (reason) {
    case REASONS.NO_WORKSPACE:
      return `${PREFIX}no folder is open. Open the project folder first.`;
    case REASONS.NO_RUN: {
      const folders = Array.isArray(detail.folders)
        ? detail.folders.join(", ")
        : "";
      const unread = detail.passedOver
        ? ` (${unreadableLedgers(detail.passedOver)})`
        : "";
      return `${PREFIX}no auto-build ledger was found in the workspace. Looked in ${LEDGER_DIRS.join("/ and ")}/ of: ${folders}${unread}.`;
    }
    case REASONS.CANCELLED:
      return null;
    case REASONS.INVALID_SETTING:
      return `${PREFIX}the setting ${CONFIG_SECTION}.${detail.setting} is not used: ${detail.why}.`;
    case REASONS.API_UNREACHABLE:
      return `${PREFIX}the Session Analytics API did not answer at ${detail.url}. Start it with ${SERVE_COMMAND} in the CCT checkout.`;
    case REASONS.RUN_NOT_SERVED:
      return `${PREFIX}the API at ${detail.url} does not serve this run: it reads another ledger root. Start it with ${AUTO_BUILD_ROOT_ENV} set to this workspace's ${CCT_DIR} directory (${detail.cctDir}).`;
    case REASONS.RECORD_UNREADABLE:
      return `${PREFIX}the API's answer is not the review record (status ${detail.status ?? "none"}).`;
    case REASONS.STUDIO_UNREACHABLE:
      return `${PREFIX}the Studio did not answer at ${detail.url}.`;
    case REASONS.FILE_MISSING:
      return `${PREFIX}${detail.relative ?? "the file"} is not in the workspace.`;
    case REASONS.PATH_REFUSED:
      return `${PREFIX}a name or path from the ledger or the record was refused: it is not a plain name or it leads outside the workspace folder.`;
    case REASONS.NOTHING_TO_PLACE:
      // The requested text is never echoed: it came from outside the record.
      return Array.isArray(detail.offered) && detail.offered.length > 0
        ? `${PREFIX}the requested command is not one the record offers. Run "Put a Run Command in the Terminal" without one to pick from the ${detail.offered.length} it offers.`
        : `${PREFIX}the record carries no command to put in a terminal.`;
    default:
      return `${PREFIX}${reason}.`;
  }
}

/**
 * @param {string} terminalName
 * @param {string} text
 */
function placedMessage(terminalName, text) {
  const session = text.startsWith(REVIEW_DECIDE_COMMAND)
    ? " It is a Claude Code command: at a shell prompt, clear the line, start Claude Code there and place it again."
    : "";
  return `${PREFIX}typed "${text}" into the terminal "${terminalName}". It was not run: press Enter there to run it.${session}`;
}

/**
 * FR-2: how many ledger directories were left out of the run list.
 * @param {number} count
 */
function unreadableLedgers(count) {
  return count === 1
    ? "1 ledger directory has no readable run state"
    : `${count} ledger directories have no readable run state`;
}

/** The text of a decision document the extension no longer holds (e.g. a tab restored after a reload). */
const DOCUMENT_GONE = `${PREFIX}this document is no longer held. Run "Show What the Run Waits For" again to read the record.\n`;

module.exports = {
  messageFor,
  placedMessage,
  unreadableLedgers,
  DOCUMENT_GONE,
};
