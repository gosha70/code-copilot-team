"use strict";

// FR-4 and FR-11: the two settings, the two GET requests, and the mapping of
// an answer to ok or a reason. The extension makes no other request.

const http = require("http");
const {
  LOOPBACK_HOSTS,
  HTTP_PROTOCOL,
  API_REVIEW_PATH,
  STUDIO_PAGE_PATH,
  KEY_PLACEHOLDER,
  REQUEST_TIMEOUT_MS,
  PAGE_TIMEOUT_MS,
  MAX_RECORD_BYTES,
  REASONS,
} = require("./constants");

/**
 * FR-4: an http URL on a loopback host, with no user name, password, query or fragment.
 * @param {unknown} value
 * @returns {{ ok: true, base: string } | { ok: false, why: string }}
 */
function checkLoopbackUrl(value) {
  if (typeof value !== "string" || value.trim() === "") {
    return { ok: false, why: "it is empty or not text" };
  }
  let url;
  try {
    url = new URL(value);
  } catch {
    return { ok: false, why: "it is not a URL" };
  }
  if (url.protocol !== HTTP_PROTOCOL) {
    return { ok: false, why: "only an http URL is used" };
  }
  if (!LOOPBACK_HOSTS.includes(url.hostname)) {
    return {
      ok: false,
      why: `its host must be ${LOOPBACK_HOSTS.join(" or ")}`,
    };
  }
  if (url.username !== "" || url.password !== "") {
    return { ok: false, why: "it carries a user name or password" };
  }
  if (
    url.search !== "" ||
    url.hash !== "" ||
    value.includes("?") ||
    value.includes("#")
  ) {
    return { ok: false, why: "it carries a query or fragment" };
  }
  const base = `${url.origin}${url.pathname}`.replace(/\/+$/, "");
  return { ok: true, base };
}

/**
 * @param {string} base a checked base URL
 * @param {string} key a checked run key
 */
function reviewUrl(base, key) {
  return (
    base + API_REVIEW_PATH.replace(KEY_PLACEHOLDER, encodeURIComponent(key))
  );
}

/**
 * @param {string} base a checked base URL
 * @param {string} key a checked run key
 */
function pageUrl(base, key) {
  return (
    base + STUDIO_PAGE_PATH.replace(KEY_PLACEHOLDER, encodeURIComponent(key))
  );
}

/**
 * One GET with a timeout. Never follows a redirect.
 * @param {string} url
 * @param {{ timeoutMs?: number, maxBytes?: number }} [options]
 * @returns {Promise<{ answered: false, timedOut?: boolean } | { answered: true, status: number, body: string, tooLarge: boolean }>}
 */
function get(url, options = {}) {
  const timeoutMs = options.timeoutMs ?? REQUEST_TIMEOUT_MS;
  const maxBytes = options.maxBytes ?? MAX_RECORD_BYTES;
  return new Promise((resolve) => {
    let settled = false;
    /** @param {any} value */
    const finish = (value) => {
      if (!settled) {
        settled = true;
        clearTimeout(timer);
        resolve(value);
      }
    };
    const request = http.request(url, { method: "GET" }, (response) => {
      /** @type {Buffer[]} */
      const chunks = [];
      let size = 0;
      let tooLarge = false;
      response.on("data", (chunk) => {
        if (settled) {
          return;
        }
        size += chunk.length;
        if (size > maxBytes) {
          tooLarge = true;
          response.destroy();
          finish({
            answered: true,
            status: response.statusCode ?? 0,
            body: "",
            tooLarge,
          });
          return;
        }
        chunks.push(chunk);
      });
      response.on("end", () => {
        finish({
          answered: true,
          status: response.statusCode ?? 0,
          body: Buffer.concat(chunks).toString("utf8"),
          tooLarge,
        });
      });
      response.on("error", () => finish({ answered: false }));
    });
    const timer = setTimeout(() => {
      // Destroying the request destroys its socket and with it any response;
      // a late data, end or error event finds `settled` set and does nothing.
      request.destroy();
      finish({ answered: false, timedOut: true });
    }, timeoutMs);
    request.on("error", () => finish({ answered: false }));
    request.end();
  });
}

/**
 * GET the review record of a run and check it is that run's.
 * @param {string} apiBase a checked base URL
 * @param {{ key: string, feature_id: string }} run
 * @param {{ timeoutMs?: number }} [options]
 * @returns {Promise<{ ok: true, record: any, url: string } | { ok: false, reason: string, url: string, status?: number }>}
 */
async function fetchRecord(apiBase, run, options = {}) {
  const url = reviewUrl(apiBase, run.key);
  const answer = await get(url, options);
  if (!answer.answered) {
    return { ok: false, reason: REASONS.API_UNREACHABLE, url };
  }
  if (answer.status === 404) {
    return {
      ok: false,
      reason: REASONS.RUN_NOT_SERVED,
      url,
      status: answer.status,
    };
  }
  if (answer.status !== 200 || answer.tooLarge) {
    return {
      ok: false,
      reason: REASONS.RECORD_UNREADABLE,
      url,
      status: answer.status,
    };
  }
  let record;
  try {
    record = JSON.parse(answer.body);
  } catch {
    return {
      ok: false,
      reason: REASONS.RECORD_UNREADABLE,
      url,
      status: answer.status,
    };
  }
  if (
    !record ||
    typeof record !== "object" ||
    Array.isArray(record) ||
    typeof record.feature_id !== "string" ||
    typeof record.key !== "string"
  ) {
    return {
      ok: false,
      reason: REASONS.RECORD_UNREADABLE,
      url,
      status: answer.status,
    };
  }
  if (record.feature_id !== run.feature_id || record.key !== run.key) {
    return {
      ok: false,
      reason: REASONS.RUN_NOT_SERVED,
      url,
      status: answer.status,
    };
  }
  return { ok: true, record, url };
}

/**
 * GET the Studio's page of a run; any 2xx answer is an answer. A refused
 * connection fails at once; a Studio that is compiling the page is waited for.
 * @param {string} studioBase a checked base URL
 * @param {string} key a checked run key
 * @param {{ timeoutMs?: number }} [options]
 * @returns {Promise<{ ok: true, url: string } | { ok: false, reason: string, url: string, timedOut: boolean }>}
 */
async function checkPage(studioBase, key, options = {}) {
  const url = pageUrl(studioBase, key);
  const answer = await get(url, { timeoutMs: PAGE_TIMEOUT_MS, ...options });
  if (!answer.answered || answer.status < 200 || answer.status >= 300) {
    return {
      ok: false,
      reason: REASONS.STUDIO_UNREACHABLE,
      url,
      timedOut: !answer.answered && answer.timedOut === true,
    };
  }
  return { ok: true, url };
}

module.exports = {
  checkLoopbackUrl,
  reviewUrl,
  pageUrl,
  get,
  fetchRecord,
  checkPage,
};
