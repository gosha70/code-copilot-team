"use strict";

// Fixed internal values of the extension. The two URL defaults are not here:
// they are the manifest's (package.json, contributes.configuration).

const CONFIG_SECTION = "cctReview";
const SETTING_API_URL = "apiUrl";
const SETTING_STUDIO_URL = "studioUrl";

const COMMAND_OPEN_REVIEW_PAGE = "cctReview.openReviewPage";
const COMMAND_OPEN_SPEC = "cctReview.openSpec";
const COMMAND_OPEN_EVIDENCE = "cctReview.openEvidence";
const COMMAND_OPEN_CHANGED_FILE = "cctReview.openChangedFile";
const COMMAND_SHOW_WAITS_FOR = "cctReview.showWaitsFor";
const COMMAND_PLACE_COMMAND = "cctReview.placeCommand";
const COMMANDS = Object.freeze([
  COMMAND_OPEN_REVIEW_PAGE,
  COMMAND_OPEN_SPEC,
  COMMAND_OPEN_EVIDENCE,
  COMMAND_OPEN_CHANGED_FILE,
  COMMAND_SHOW_WAITS_FOR,
  COMMAND_PLACE_COMMAND,
]);

const CCT_DIR = ".cct";
const ARCHIVE_LEDGER_DIR = `${CCT_DIR}/auto-build-archive`;
const LEDGER_DIRS = Object.freeze([
  `${CCT_DIR}/auto-build`,
  ARCHIVE_LEDGER_DIR,
]);
const STATE_FILE = "state.json";
const SPECS_DIR = "specs";
const SPEC_FILE = "spec.md";

// FR-3: one path segment of letters, digits, '.', '_' and '-', not starting with '.'.
const NAME_PATTERN = /^[A-Za-z0-9_-][A-Za-z0-9._-]*$/;

const REQUEST_TIMEOUT_MS = 5000;
// The Studio runs as a development server and compiles the page on its first
// request, which takes several seconds; 5 were not enough on a busy machine.
const PAGE_TIMEOUT_MS = 30000;
const MAX_RECORD_BYTES = 8 * 1024 * 1024;
const LOOPBACK_HOSTS = Object.freeze(["127.0.0.1", "localhost"]);
const HTTP_PROTOCOL = "http:";
const API_REVIEW_PATH = "/api/runs/{key}/review";
const STUDIO_PAGE_PATH = "/runs/{key}";
const KEY_PLACEHOLDER = "{key}";

const TERMINAL_NAME = "CCT review";
const PAGE_VIEW_TYPE = "cctReview.page";
const WAITS_FOR_SCHEME = "cct-review";

const REVIEW_DECIDE_COMMAND = "/review-decide";
const REVIEW_DECIDE_CHOICES = Object.freeze(["approve", "reject", "retry"]);
const RESUME_COMMAND_SCRIPT = "scripts/auto-build-loop.sh";
const RESUME_FLAG = "--resume";

const ENFORCEMENT_LINE =
  "Shows what the auto-build driver recorded. It enforces nothing and decides nothing: gates, caps and decisions are the driver's.";
const DECISION_SECTION_LINE =
  'What each choice does is on the review page, section "What needs a decision".';

// /review-decide reads .cct/review/, --resume reads .cct/auto-build/ and a
// sign-off line goes in the feature's one summary: none reaches the archive.
const ARCHIVED_RUN_LINES = Object.freeze([
  `This run is archived: its ledger is under ${ARCHIVE_LEDGER_DIR}/.`,
  `${REVIEW_DECIDE_COMMAND}, ${RESUME_FLAG} and a sign-off line act on the project's current run, not on this one, so this document offers none of them. Any recorded action below is history.`,
]);

// FR-11: the closed list of reasons a command result can carry.
const REASONS = Object.freeze({
  NO_WORKSPACE: "no_workspace",
  NO_RUN: "no_run",
  CANCELLED: "cancelled",
  INVALID_SETTING: "invalid_setting",
  API_UNREACHABLE: "api_unreachable",
  RUN_NOT_SERVED: "run_not_served",
  RECORD_UNREADABLE: "record_unreadable",
  STUDIO_UNREACHABLE: "studio_unreachable",
  FILE_MISSING: "file_missing",
  FILE_NOT_TEXT: "file_not_text",
  NO_CHANGED_FILES: "no_changed_files",
  PATH_REFUSED: "path_refused",
  NOTHING_TO_PLACE: "nothing_to_place",
});

const SERVE_COMMAND = "./scripts/session-analytics serve";
const AUTO_BUILD_ROOT_ENV = "CCT_SA_AUTO_BUILD_ROOT";

module.exports = {
  CONFIG_SECTION,
  SETTING_API_URL,
  SETTING_STUDIO_URL,
  COMMAND_OPEN_REVIEW_PAGE,
  COMMAND_OPEN_SPEC,
  COMMAND_OPEN_EVIDENCE,
  COMMAND_OPEN_CHANGED_FILE,
  COMMAND_SHOW_WAITS_FOR,
  COMMAND_PLACE_COMMAND,
  COMMANDS,
  CCT_DIR,
  ARCHIVE_LEDGER_DIR,
  LEDGER_DIRS,
  STATE_FILE,
  SPECS_DIR,
  SPEC_FILE,
  NAME_PATTERN,
  REQUEST_TIMEOUT_MS,
  PAGE_TIMEOUT_MS,
  MAX_RECORD_BYTES,
  LOOPBACK_HOSTS,
  HTTP_PROTOCOL,
  API_REVIEW_PATH,
  STUDIO_PAGE_PATH,
  KEY_PLACEHOLDER,
  TERMINAL_NAME,
  PAGE_VIEW_TYPE,
  WAITS_FOR_SCHEME,
  REVIEW_DECIDE_COMMAND,
  REVIEW_DECIDE_CHOICES,
  RESUME_COMMAND_SCRIPT,
  RESUME_FLAG,
  ENFORCEMENT_LINE,
  DECISION_SECTION_LINE,
  ARCHIVED_RUN_LINES,
  REASONS,
  SERVE_COMMAND,
  AUTO_BUILD_ROOT_ENV,
};
