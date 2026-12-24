"use strict";

// FR-4 (settings, the two GETs) and FR-11 (an answer mapped to ok or a reason).

const test = require("node:test");
const assert = require("node:assert/strict");
const http = require("http");
const fs = require("fs");
const path = require("path");
const {
  checkLoopbackUrl,
  fetchRecord,
  checkPage,
  reviewUrl,
  pageUrl,
} = require("../../src/api");
const { REQUEST_TIMEOUT_MS } = require("../../src/constants");
const { messageFor } = require("../../src/messages");
const { PACKAGE_DIR, sampleRecord } = require("./helpers");

const manifest = JSON.parse(
  fs.readFileSync(path.join(PACKAGE_DIR, "package.json"), "utf8"),
);
const properties = manifest.contributes.configuration.properties;

test("settings: the manifest defaults pass", () => {
  assert.deepEqual(checkLoopbackUrl(properties["cctReview.apiUrl"].default), {
    ok: true,
    base: "http://127.0.0.1:8765",
  });
  assert.deepEqual(
    checkLoopbackUrl(properties["cctReview.studioUrl"].default),
    { ok: true, base: "http://127.0.0.1:3000" },
  );
  assert.deepEqual(checkLoopbackUrl("http://localhost:3000/"), {
    ok: true,
    base: "http://localhost:3000",
  });
});

test("settings: https, another host, a user name, a query, a fragment and not a URL are refused and named", () => {
  const cases = [
    ["https://127.0.0.1:8765", /http/],
    ["http://example.com:8765", /host/],
    ["http://127.0.0.2:8765", /host/],
    ["http://localhost.example.com", /host/],
    ["http://user@127.0.0.1:8765", /user name/],
    ["http://user:pw@127.0.0.1:8765", /user name or password/],
    ["http://127.0.0.1:8765/?a=1", /query/],
    ["http://127.0.0.1:8765/#x", /fragment/],
    ["http://127.0.0.1:8765/?", /query/],
    ["not a url", /not a URL/],
    ["", /empty/],
    [42, /empty or not text/],
  ];
  for (const [value, why] of cases) {
    const checked = checkLoopbackUrl(value);
    assert.equal(checked.ok, false, String(value));
    assert.match(
      /** @type {any} */ (checked).why,
      /** @type {RegExp} */ (why),
      String(value),
    );
  }
  const message = messageFor("invalid_setting", {
    setting: "apiUrl",
    why: "only an http URL is used",
  });
  assert.match(String(message), /cctReview\.apiUrl/);
  assert.match(String(message), /only an http URL is used/);
});

test("requests: the two URLs are built from the checked base and the key", () => {
  assert.equal(
    reviewUrl("http://127.0.0.1:1", "k-1"),
    "http://127.0.0.1:1/api/runs/k-1/review",
  );
  assert.equal(
    pageUrl("http://127.0.0.1:1", "k-1"),
    "http://127.0.0.1:1/runs/k-1",
  );
});

/**
 * A server on a loopback port that answers by path.
 * @param {import('node:test').TestContext} t
 * @param {(req: http.IncomingMessage, res: http.ServerResponse) => void} handler
 */
async function serve(t, handler) {
  /** @type {string[]} */
  const methods = [];
  const server = http.createServer((req, res) => {
    methods.push(req.method || "");
    handler(req, res);
  });
  await new Promise((resolve) =>
    server.listen(0, "127.0.0.1", () => resolve(undefined)),
  );
  t.after(() => {
    server.closeAllConnections();
    server.close();
  });
  const { port } = /** @type {import('net').AddressInfo} */ (server.address());
  return { base: `http://127.0.0.1:${port}`, methods };
}

const run = { key: "41001-532000001", feature_id: "sample-greeting" };

test("requests: 200 with the record, and only GET was received", async (t) => {
  const record = sampleRecord();
  const { base, methods } = await serve(t, (req, res) => {
    if (req.url === `/api/runs/${run.key}/review`) {
      res.writeHead(200, { "content-type": "application/json" });
      res.end(JSON.stringify(record));
    } else if (req.url === `/runs/${run.key}`) {
      res.writeHead(200);
      res.end("<html></html>");
    } else {
      res.writeHead(404);
      res.end();
    }
  });
  const answer = await fetchRecord(base, run);
  assert.equal(answer.ok, true);
  assert.deepEqual(/** @type {any} */ (answer).record, record);
  assert.deepEqual(await checkPage(base, run.key), {
    ok: true,
    url: `${base}/runs/${run.key}`,
  });
  assert.deepEqual(methods, ["GET", "GET"]);
});

test("requests: 404 is run_not_served", async (t) => {
  const { base } = await serve(t, (_req, res) => {
    res.writeHead(404);
    res.end("{}");
  });
  const answer = await fetchRecord(base, run);
  assert.equal(answer.ok, false);
  assert.equal(/** @type {any} */ (answer).reason, "run_not_served");
});

test("requests: a record naming another feature or run is run_not_served", async (t) => {
  const { base } = await serve(t, (_req, res) => {
    res.writeHead(200);
    res.end(JSON.stringify({ ...sampleRecord(), feature_id: "other" }));
  });
  assert.equal(
    /** @type {any} */ (await fetchRecord(base, run)).reason,
    "run_not_served",
  );
  assert.equal(
    /** @type {any} */ (await fetchRecord(base, { ...run, key: "other-key" }))
      .reason,
    "run_not_served",
  );
});

test("requests: another status is record_unreadable with the status", async (t) => {
  const { base } = await serve(t, (_req, res) => {
    res.writeHead(500);
    res.end("boom");
  });
  const answer = /** @type {any} */ (await fetchRecord(base, run));
  assert.equal(answer.reason, "record_unreadable");
  assert.equal(answer.status, 500);
  assert.match(String(messageFor("record_unreadable", answer)), /status 500/);
});

test("requests: a body that is not JSON, or not a record, is record_unreadable", async (t) => {
  for (const body of ["<html>", "[]", '{"key": 1}', "null"]) {
    const { base } = await serve(t, (_req, res) => {
      res.writeHead(200);
      res.end(body);
    });
    assert.equal(
      /** @type {any} */ (await fetchRecord(base, run)).reason,
      "record_unreadable",
      body,
    );
  }
});

test("requests: a body over the size limit is record_unreadable", async (t) => {
  const { base } = await serve(t, (_req, res) => {
    res.writeHead(200);
    res.end("x".repeat(2048));
  });
  const { get } = require("../../src/api");
  const answer = /** @type {any} */ (
    await get(`${base}/x`, { maxBytes: 1024 })
  );
  assert.equal(answer.tooLarge, true);
});

test("requests: no answer within the timeout is api_unreachable, and the page is studio_unreachable", async (t) => {
  const { base } = await serve(t, () => {
    // never answers
  });
  const started = Date.now();
  const answer = /** @type {any} */ (
    await fetchRecord(base, run, { timeoutMs: 300 })
  );
  assert.equal(answer.reason, "api_unreachable");
  assert.ok(Date.now() - started < 3000);
  const page = /** @type {any} */ (
    await checkPage(base, run.key, { timeoutMs: 300 })
  );
  assert.equal(page.reason, "studio_unreachable");
  assert.match(
    String(messageFor("studio_unreachable", page)),
    /did not answer in time .*still be compiling the page.*try again/i,
  );
  const message = String(messageFor("api_unreachable", answer));
  assert.match(
    message,
    new RegExp(answer.url.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")),
  );
  assert.match(message, /\.\/scripts\/session-analytics serve/);
});

test("requests: a refused connection is api_unreachable and studio_unreachable", async () => {
  const server = http.createServer();
  await new Promise((resolve) =>
    server.listen(0, "127.0.0.1", () => resolve(undefined)),
  );
  const { port } = /** @type {import('net').AddressInfo} */ (server.address());
  await new Promise((resolve) => server.close(() => resolve(undefined)));
  const base = `http://127.0.0.1:${port}`;
  assert.equal(
    /** @type {any} */ (await fetchRecord(base, run)).reason,
    "api_unreachable",
  );
  const started = Date.now();
  const page = /** @type {any} */ (await checkPage(base, run.key));
  assert.equal(page.reason, "studio_unreachable");
  assert.ok(Date.now() - started < 2000, "a refused connection was waited for");
  const message = String(messageFor("studio_unreachable", page));
  assert.match(message, /the Studio did not answer at http/);
  assert.doesNotMatch(message, /compiling/);
});

test("requests: a page that takes longer than the record's limit (the Studio compiling it) still opens", async (t) => {
  const { base } = await serve(t, (_req, res) => {
    setTimeout(() => {
      res.writeHead(200);
      res.end("<html></html>");
    }, REQUEST_TIMEOUT_MS + 500);
  });
  assert.equal((await checkPage(base, run.key)).ok, true);
});

test("requests: a page answering 500 is studio_unreachable", async (t) => {
  const { base } = await serve(t, (_req, res) => {
    res.writeHead(500);
    res.end();
  });
  assert.equal(
    /** @type {any} */ (await checkPage(base, run.key)).reason,
    "studio_unreachable",
  );
});

test("requests: a redirect is not followed", async (t) => {
  const { base, methods } = await serve(t, (_req, res) => {
    res.writeHead(302, { location: "http://example.com/" });
    res.end();
  });
  assert.equal(
    /** @type {any} */ (await fetchRecord(base, run)).reason,
    "record_unreadable",
  );
  assert.deepEqual(methods, ["GET"]);
});
