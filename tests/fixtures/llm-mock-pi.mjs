#!/usr/bin/env node
// A stand-in for `pi` in the LLM catalog's Pi tests (#400 S7, #562). The
// suites put it first on PATH as `pi`, behind the stub gateway
// (llm-stub-gateway.py), as the real pi 0.83.0 runs in the S7 capture.
//
// It does what that capture saw Pi do:
// - `-e <file>` loads an extension for the launch, after the ones it
//   discovers in <agent dir>/extensions (unless --no-extensions): the
//   extension's default export gets an API with registerProvider(id, config)
//   and on(event, handler). A registered provider wins over a `models.json`
//   one of the same id. A TypeScript extension (`.ts`, as pi-code's CCT
//   runtime is) is not loaded: Node runs no TypeScript on its own.
// - `--provider <id> --model <id>` (else settings.json's defaults) picks the
//   provider and model; an unknown provider is `Error: Unknown provider
//   "<id>". ...`, exit 1. A key is the provider's apiKey with $VAR and
//   ${VAR} read from the environment ($$ a literal $), or --api-key; none is
//   "No API key found for <provider>.", exit 1 (pi-capture.md, section 9).
// - It sends the turn to the provider's api: anthropic-messages (POST
//   <baseUrl>/v1/messages, the key as x-api-key, plus Authorization: Bearer
//   with authHeader), openai-responses (<baseUrl>/responses) or
//   openai-completions (<baseUrl>/chat/completions), each with the key as
//   a Bearer token, the provider's headers too; streamed; the tool `bash`
//   ({command}); the system prompt with --append-system-prompt's text; an
//   `@file.png` as an image; a model declared reasoning gets thinking
//   (Anthropic), reasoning_effort (Chat Completions) or reasoning.effort
//   (Responses), at --thinking's level, medium by default; the model's
//   maxTokens as the output cap.
// - Before each turn it runs the turn_start handlers, whose ctx.abort() ends
//   the run ("Request aborted"); before each tool call the tool_call
//   handlers, whose {block: true, reason} or error blocks it (its result is
//   the reason, isError true), and an unblocked bash call runs in its
//   working directory; after each turn the turn_end handlers, with the
//   turn's message and toolResults.
// - `-p --mode json` prints Pi's events (session, agent_start, turn_start,
//   message_start/update/end, tool_execution_start/end, turn_end,
//   agent_end, auto_retry_start/end, agent_settled). An HTTP error ends the
//   run with an assistant message whose stopReason is "error" and whose
//   errorMessage starts with the status, worded by the api: "<status>
//   <body>" (anthropic-messages), "<status>: <error>" (openai-completions),
//   "OpenAI API error (<status>): <error>" (openai-responses), the body's
//   JSON compact and <error> its `error` object. A 5xx, and a reply that
//   does not stream, are retried three times, each retry a new agent run
//   (agent_end, auto_retry_start, agent_start, turn_start), with no delay of
//   Pi's own backoff, then end the same way (pi-probe-capture.md). Pi exits
//   0 either way.
// - Unless --no-session it writes the session file
//   <agent dir>/sessions/--<cwd, / as ->--/<time>_<id>.jsonl: a session
//   record, model_change, and a message record per message, each with an
//   id; --session-id names it, and an existing one is appended to; a
//   --fork's file names its parent (parentSession) and holds the parent's
//   entries first, as Pi copies them.
// With CCT_MOCK_PI_LOG set, each run first appends a JSON line there: its
// argv, working directory and the names of the variables it was given.
// `--version` prints "0.83.0". The mock stops after MAX_TURNS, a cap of its
// own. CCT_PROBE_MOCK_PI_CRASH=1 exits with status 139 after its answer, the
// status a shell reports for a SIGSEGV death, with no signal raised.
// CCT_MOCK_PI_SKIP_EXT=<file name> leaves the extension of that name
// unloaded, as a Pi that failed to load it would; with
// CCT_MOCK_PI_SKIP_EXT_IN=image only in a run given an image, and with
// CCT_MOCK_PI_SKIP_EXT_IN=text only in one given none.

import { appendFileSync, existsSync, mkdirSync, readdirSync, readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { randomBytes, randomUUID } from "node:crypto";
import { homedir } from "node:os";
import { basename, join, resolve } from "node:path";
import { pathToFileURL } from "node:url";

const VERSION = "0.83.0";
const MAX_TURNS = 50;
const RETRIES = 3;
const SHELL_TOOL = "bash";
const DEFAULT_THINKING = "medium";
const ANTHROPIC_THINKING_BUDGET = 1024;
const TOOL_TIMEOUT_MS = 60000;
const CRASH_STATUS = 139;
const noKey = (id) => `No API key found for ${id}.\n\nUse /login to log into a provider via OAuth or API key. See:\ndocs/providers.md`;
const VALUED = new Set(["-e", "--extension", "--provider", "--model", "--session-id", "--session", "--fork",
  "--session-dir", "--name", "-n", "--mode", "--system-prompt", "--append-system-prompt", "--thinking",
  "--api-key", "--tools", "-t", "--models", "--exclude-tools"]);
const FLAGS = new Set(["-p", "--print", "--no-session", "--no-extensions", "-ne", "-c", "--continue", "-r",
  "--resume", "--offline", "--verbose", "--no-tools", "-nt", "--no-builtin-tools", "-nbt", "--no-skills", "-ns",
  "--no-context-files", "-nc"]);

function parse(argv) {
  const o = { ext: [], append: [], words: [], images: [], files: [] };
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (VALUED.has(a) && i + 1 < argv.length) {
      const v = argv[++i];
      if (a === "-e" || a === "--extension") o.ext.push(v);
      else if (a === "--append-system-prompt") o.append.push(v);
      else o[a.replace(/^-+/, "")] = v;
    } else if (FLAGS.has(a)) {
      o[a.replace(/^-+/, "")] = true;
    } else if (a.startsWith("@")) {
      (a.toLowerCase().endsWith(".png") ? o.images : o.files).push(a.slice(1));
    } else if (a.startsWith("-") && a !== "-") {
      process.stderr.write(`Error: Unknown option: ${a}\n`);
      process.exit(2);
    } else {
      o.words.push(a);
    }
  }
  return o;
}

function resolveValue(value) {
  if (typeof value !== "string") return value;
  return value.replace(/\$\$|\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*)/g,
    (m, braced, bare) => (m === "$$" ? "$" : (process.env[braced || bare] ?? "")));
}

function readJson(path) {
  try { return JSON.parse(readFileSync(path, "utf8")); } catch { return {}; }
}

function emit(on, event) {
  if (on) process.stdout.write(JSON.stringify(event) + "\n");
}

function sessionStore(agentDir, opts, cwd) {
  if (opts["no-session"]) return { write() {} };
  const dir = opts["session-dir"] || process.env.PI_CODING_AGENT_SESSION_DIR
    || join(agentDir, "sessions", `--${cwd.replace(/^\//, "").replace(/\//g, "-")}--`);
  mkdirSync(dir, { recursive: true });
  const id = opts["session-id"] || randomUUID();
  const found = readdirSync(dir).find((n) => n.endsWith(`_${id}.jsonl`));
  const path = found ? join(dir, found) : join(dir, `${new Date().toISOString().replace(/[:.]/g, "-")}_${id}.jsonl`);
  if (!found) {
    const parent = opts.fork ? readdirSync(dir).find((n) => n.endsWith(`_${opts.fork}.jsonl`)) : null;
    if (opts["session-id"] && !parent) {
      process.stderr.write(`Warning: No project session found with id '${id}'; creating a new session with that id.\n`);
    }
    const header = { type: "session", version: 3, id, timestamp: new Date().toISOString(), cwd };
    if (parent) header.parentSession = join(dir, parent);
    appendFileSync(path, JSON.stringify(header) + "\n");
    // A fork holds its parent's entries first, ids and times unchanged
    // (pi-capture.md, section 12).
    if (parent) {
      for (const line of readFileSync(join(dir, parent), "utf8").split("\n")) {
        let rec = null;
        try { rec = JSON.parse(line); } catch { /* blank or partial */ }
        if (rec && rec.type !== "session") appendFileSync(path, `${line}\n`);
      }
    }
  }
  return { id, write(rec) {
    appendFileSync(path, JSON.stringify({ ...rec, id: randomBytes(4).toString("hex"), timestamp: new Date().toISOString() }) + "\n");
  } };
}

async function loadExtensions(agentDir, opts) {
  const providers = {};
  const handlers = {};
  const api = {
    registerProvider(id, config) { providers[id] = config; },
    unregisterProvider(id) { delete providers[id]; },
    on(event, fn) { (handlers[event] ||= []).push(fn); },
  };
  const paths = [];
  const discovered = join(agentDir, "extensions");
  if (!opts["no-extensions"] && existsSync(discovered)) {
    for (const n of readdirSync(discovered).sort()) if (/\.m?js$/.test(n)) paths.push(join(discovered, n));
  }
  paths.push(...opts.ext.filter((p) => !p.endsWith(".ts")));
  const only = process.env.CCT_MOCK_PI_SKIP_EXT_IN;
  const skip = !only || only === (opts.images.length ? "image" : "text") ? process.env.CCT_MOCK_PI_SKIP_EXT : "";
  for (const p of paths) {
    if (skip && basename(p) === skip) continue;
    const mod = await import(pathToFileURL(resolve(p)).href);
    await mod.default(api);
  }
  return { providers, handlers };
}

function requestFor(provider, model, opts, history, system, key) {
  const level = opts.thinking || DEFAULT_THINKING;
  const tool = { name: SHELL_TOOL, description: "Execute bash commands",
    parameters: { type: "object", properties: { command: { type: "string" } }, required: ["command"] } };
  const headers = { "content-type": "application/json" };
  for (const [k, v] of Object.entries(provider.headers || {})) headers[k.toLowerCase()] = resolveValue(v);
  const base = (provider.baseUrl || "").replace(/\/$/, "");
  if (provider.api === "anthropic-messages") {
    headers["x-api-key"] = key;
    if (provider.authHeader) headers.authorization ||= `Bearer ${key}`;
    const body = { model: model.id, max_tokens: model.maxTokens || 4096, system, stream: true,
      tools: [{ name: tool.name, description: tool.description, input_schema: tool.parameters }],
      messages: history.map((m) => m.anthropic) };
    if (model.reasoning) body.thinking = { type: "enabled", budget_tokens: ANTHROPIC_THINKING_BUDGET };
    return { url: `${base}/v1/messages`, headers, body };
  }
  headers.authorization ||= `Bearer ${key}`;
  if (provider.api === "openai-responses") {
    const body = { model: model.id, instructions: system, stream: true, max_output_tokens: model.maxTokens || 4096,
      tools: [{ type: "function", ...tool }], input: history.flatMap((m) => m.responses) };
    if (model.reasoning) body.reasoning = { effort: level };
    return { url: `${base}/responses`, headers, body };
  }
  const body = { model: model.id, stream: true, max_tokens: model.maxTokens || 4096,
    tools: [{ type: "function", function: tool }],
    messages: [{ role: "system", content: system }, ...history.flatMap((m) => m.chat)] };
  if (model.reasoning) body.reasoning_effort = level;
  return { url: `${base}/chat/completions`, headers, body };
}

async function sse(res) {
  const out = [];
  const text = await res.text();
  for (const line of text.split("\n")) {
    if (!line.startsWith("data:")) continue;
    const data = line.slice(5).trim();
    if (data === "[DONE]") continue;
    try { out.push(JSON.parse(data)); } catch { /* not JSON */ }
  }
  return out;
}

// The streamed reply as {thinking, text, calls: [{id, name, input}], done,
// output}: output is the output tokens the endpoint reported.
function readReply(api, events) {
  const r = { thinking: "", text: "", calls: [], done: false, output: 0 };
  if (api === "anthropic-messages") {
    const blocks = [];
    for (const e of events) {
      if (e.type === "content_block_start") blocks[e.index] = { ...e.content_block, json: "" };
      else if (e.type === "content_block_delta") {
        const b = blocks[e.index];
        if (e.delta.type === "text_delta") b.text = (b.text || "") + e.delta.text;
        if (e.delta.type === "thinking_delta") b.thinking = (b.thinking || "") + e.delta.thinking;
        if (e.delta.type === "input_json_delta") b.json += e.delta.partial_json;
      } else if (e.type === "message_delta") {
        if (e.delta.stop_reason) r.done = true;
        if (e.usage && typeof e.usage.output_tokens === "number") r.output = e.usage.output_tokens;
      }
    }
    for (const b of blocks.filter(Boolean)) {
      if (b.type === "text") r.text += b.text || "";
      if (b.type === "thinking") r.thinking += b.thinking || "";
      if (b.type === "tool_use") r.calls.push({ id: b.id, name: b.name, input: JSON.parse(b.json || "{}") });
    }
    return r;
  }
  if (api === "openai-responses") {
    const done = events.find((e) => e.type === "response.completed");
    if (!done) return r;
    r.done = true;
    r.output = (done.response.usage || {}).output_tokens || 0;
    for (const item of done.response.output || []) {
      if (item.type === "message") r.text += (item.content || []).map((c) => c.text || "").join("");
      if (item.type === "reasoning") r.thinking += (item.summary || []).map((s) => s.text || "").join("");
      if (item.type === "function_call") r.calls.push({ id: item.call_id, name: item.name, input: JSON.parse(item.arguments || "{}") });
    }
    return r;
  }
  const calls = [];
  for (const e of events) {
    const choice = (e.choices || [])[0] || {};
    const d = choice.delta || {};
    if (d.content) r.text += d.content;
    if (d.reasoning_content) r.thinking += d.reasoning_content;
    for (const t of d.tool_calls || []) {
      const c = (calls[t.index] ||= { id: "", name: "", args: "" });
      if (t.id) c.id = t.id;
      if (t.function?.name) c.name = t.function.name;
      if (t.function?.arguments) c.args += t.function.arguments;
    }
    if (choice.finish_reason) r.done = true;
    if (e.usage && typeof e.usage.completion_tokens === "number") r.output = e.usage.completion_tokens;
  }
  r.calls = calls.filter(Boolean).map((c) => ({ id: c.id, name: c.name, input: JSON.parse(c.args || "{}") }));
  return r;
}

// The errorMessage Pi gives an HTTP error, as the S7 capture records it.
function httpError(api, status, raw) {
  let body = null;
  try { body = JSON.parse(raw); } catch { /* not JSON: as it came */ }
  if (api === "anthropic-messages") return `${status} ${body === null ? raw : JSON.stringify(body)}`;
  const inner = body !== null && typeof body === "object" && body.error !== undefined ? body.error : body;
  const text = inner === null ? raw : JSON.stringify(inner);
  return api === "openai-responses" ? `OpenAI API error (${status}): ${text}` : `${status}: ${text}`;
}

function streamError(api) {
  return api === "anthropic-messages" ? "Anthropic stream ended without a stop reason" : "Stream ended without finish_reason";
}

async function main() {
  const argv = process.argv.slice(2);
  if (process.env.CCT_MOCK_PI_LOG) {
    appendFileSync(process.env.CCT_MOCK_PI_LOG,
      JSON.stringify({ argv, cwd: process.cwd(), env: Object.keys(process.env).sort() }) + "\n");
  }
  if (argv.length === 1 && (argv[0] === "--version" || argv[0] === "-v")) {
    process.stdout.write(`${VERSION}\n`);
    return 0;
  }
  const opts = parse(argv);
  const json = opts.mode === "json";
  const cwd = process.cwd();
  const agentDir = process.env.PI_CODING_AGENT_DIR || join(homedir(), ".pi", "agent");
  const { providers: registered, handlers } = await loadExtensions(agentDir, opts);
  const settings = readJson(join(agentDir, "settings.json"));
  const providers = { ...(readJson(join(agentDir, "models.json")).providers || {}), ...registered };
  // With no provider named, Pi takes the first one it has: the registered
  // ones first, as the capture's runs without --provider did.
  const providerId = opts.provider || settings.defaultProvider || Object.keys(registered)[0] || Object.keys(providers)[0];
  const provider = providers[providerId];
  if (!provider) {
    process.stderr.write(`Error: Unknown provider "${providerId}". Use --list-models to see available providers/models.\n`);
    return 1;
  }
  const modelId = opts.model || settings.defaultModel || ((provider.models || [])[0] || {}).id;
  const model = (provider.models || []).find((m) => m.id === modelId) || { id: modelId };
  const key = opts["api-key"] || resolveValue(provider.apiKey || "");
  const store = sessionStore(agentDir, opts, cwd);
  emit(json, { type: "session", version: 3, id: store.id || randomUUID(), timestamp: new Date().toISOString(), cwd });
  if (!key) {
    process.stderr.write(`${noKey(providerId)}\n`);
    return 1;
  }
  store.write({ type: "model_change", provider: providerId, modelId });
  let system = opts["system-prompt"] || "You are a coding assistant.";
  for (const a of opts.append) system += `\n\n${a}`;
  let prompt = opts.words.join(" ");
  for (const f of opts.files) prompt = `${readFileSync(f, "utf8")}\n${prompt}`;
  const images = opts.images.map((f) => readFileSync(f).toString("base64"));
  const user = {
    anthropic: { role: "user", content: [{ type: "text", text: prompt },
      ...images.map((d) => ({ type: "image", source: { type: "base64", media_type: "image/png", data: d } }))] },
    responses: [{ type: "message", role: "user", content: [{ type: "input_text", text: prompt },
      ...images.map((d) => ({ type: "input_image", image_url: `data:image/png;base64,${d}` }))] }],
    chat: [{ role: "user", content: [{ type: "text", text: prompt },
      ...images.map((d) => ({ type: "image_url", image_url: { url: `data:image/png;base64,${d}` } }))] }],
  };
  const history = [user];
  emit(json, { type: "agent_start" });
  store.write({ type: "message", message: { role: "user", content: [{ type: "text", text: prompt }] } });
  let aborted = false;
  let retries = 0;
  let retrying = false;
  const ctx = { abort() { aborted = true; } };
  const turnEnd = async (message, toolResults) => {
    emit(json, { type: "turn_end" });
    for (const h of handlers.turn_end || []) await h({ type: "turn_end", message, toolResults }, ctx);
  };
  for (let turn = 0; turn < MAX_TURNS; turn++) {
    if (retrying) {
      emit(json, { type: "auto_retry_start" });
      emit(json, { type: "agent_start" });
      retrying = false;
    }
    emit(json, { type: "turn_start" });
    for (const h of handlers.turn_start || []) await h({ type: "turn_start", turnIndex: turn }, ctx);
    const assistant = { role: "assistant", api: provider.api, provider: providerId, model: model.id, content: [] };
    if (aborted) {
      const msg = { ...assistant, stopReason: "aborted", errorMessage: "Request aborted" };
      emit(json, { type: "message_end", message: msg });
      await turnEnd(msg, []);
      break;
    }
    let reply = null;
    let failure = "";
    let retryable = false;
    const req = requestFor(provider, model, opts, history, system, key);
    let res = null;
    try {
      res = await fetch(req.url, { method: "POST", headers: req.headers, body: JSON.stringify(req.body) });
    } catch (err) {
      failure = String(err.message || err);
    }
    if (res && !res.ok) {
      failure = httpError(provider.api, res.status, await res.text());
      retryable = res.status >= 500;
    } else if (res) {
      const events = (res.headers.get("content-type") || "").startsWith("text/event-stream") ? await sse(res) : [];
      if (!events.length) await res.text().catch(() => "");
      const r = readReply(provider.api, events);
      if (r.done) {
        reply = r;
      } else {
        failure = streamError(provider.api);
        retryable = true;
      }
    }
    if (!reply) {
      const msg = { ...assistant, stopReason: "error", errorMessage: failure };
      emit(json, { type: "message_start", message: msg });
      emit(json, { type: "message_end", message: msg });
      store.write({ type: "message", message: msg });
      await turnEnd(msg, []);
      if (retryable && retries < RETRIES) {
        // Pi retries the request as a new agent run of its own.
        emit(json, { type: "agent_end" });
        retries += 1;
        retrying = true;
        turn -= 1;
        continue;
      }
      break;
    }
    if (reply.thinking) assistant.content.push({ type: "thinking", thinking: reply.thinking });
    if (reply.text) assistant.content.push({ type: "text", text: reply.text });
    for (const c of reply.calls) assistant.content.push({ type: "toolCall", id: c.id, name: c.name, arguments: c.input });
    assistant.stopReason = reply.calls.length ? "toolUse" : "stop";
    assistant.usage = { input: 10, output: reply.output, cacheRead: 0, cacheWrite: 0, totalTokens: 10 + reply.output };
    emit(json, { type: "message_start", message: { ...assistant, content: [], stopReason: "pending" } });
    emit(json, { type: "message_update", assistantMessageEvent: { type: reply.calls.length ? "toolcall_end" : "text_end" } });
    emit(json, { type: "message_end", message: assistant });
    store.write({ type: "message", message: assistant });
    const turnAnthropic = { role: "assistant", content: [
      ...(reply.text ? [{ type: "text", text: reply.text }] : []),
      ...reply.calls.map((c) => ({ type: "tool_use", id: c.id, name: c.name, input: c.input }))] };
    const results = [];
    for (const c of reply.calls) {
      emit(json, { type: "tool_execution_start", toolCallId: c.id, toolName: c.name, args: c.input });
      let text = "";
      let isError = false;
      let blocked = null;
      for (const h of handlers.tool_call || []) {
        try {
          const out = await h({ type: "tool_call", toolCallId: c.id, toolName: c.name, input: c.input }, ctx);
          if (out && out.block) { blocked = out.reason || "Blocked"; break; }
        } catch (err) {
          blocked = String(err.message || err);
          break;
        }
      }
      if (blocked !== null) {
        text = blocked;
        isError = true;
      } else if (c.name === SHELL_TOOL) {
        const done = spawnSync("bash", ["-c", c.input.command || ""], { cwd, encoding: "utf8", timeout: TOOL_TIMEOUT_MS });
        text = `${done.stdout || ""}${done.stderr || ""}`;
        isError = done.status !== 0;
      } else {
        text = `Tool ${c.name} not found`;
        isError = true;
      }
      emit(json, { type: "tool_execution_end", toolCallId: c.id, toolName: c.name, result: { content: [{ type: "text", text }] }, isError });
      const toolResult = { role: "toolResult", toolCallId: c.id, toolName: c.name, isError, content: [{ type: "text", text }] };
      emit(json, { type: "message_start", message: toolResult });
      emit(json, { type: "message_end", message: toolResult });
      store.write({ type: "message", message: toolResult });
      results.push({ id: c.id, text, call: c, isError });
    }
    history.push({
      anthropic: turnAnthropic,
      responses: [
        ...(reply.text ? [{ type: "message", role: "assistant", content: [{ type: "output_text", text: reply.text }] }] : []),
        ...results.flatMap((r) => [
          { type: "function_call", call_id: r.id, name: r.call.name, arguments: JSON.stringify(r.call.input) },
          { type: "function_call_output", call_id: r.id, output: r.text }])],
      chat: [{ role: "assistant", content: reply.text || null,
        ...(reply.calls.length ? { tool_calls: reply.calls.map((c) => ({ id: c.id, type: "function",
          function: { name: c.name, arguments: JSON.stringify(c.input) } })) } : {}) },
      ...results.map((r) => ({ role: "tool", tool_call_id: r.id, content: r.text }))],
    });
    if (results.length) {
      history.push({
        anthropic: { role: "user", content: results.map((r) => ({ type: "tool_result", tool_use_id: r.id, content: r.text })) },
        responses: [],
        chat: [],
      });
    }
    await turnEnd(assistant, results.map((r) => ({ toolCallId: r.id, toolName: r.call.name, isError: r.isError,
      content: [{ type: "text", text: r.text }] })));
    if (!reply.calls.length) break;
  }
  emit(json, { type: "agent_end" });
  if (retries > 0) emit(json, { type: "auto_retry_end" });
  emit(json, { type: "agent_settled" });
  if (process.env.CCT_PROBE_MOCK_PI_CRASH === "1") process.exit(CRASH_STATUS);   // the status a shell reports for a SIGSEGV death; no signal is raised
  return 0;
}

main().then((code) => process.exit(code), (err) => {
  process.stderr.write(`${err.stack || err}\n`);
  process.exit(1);
});
