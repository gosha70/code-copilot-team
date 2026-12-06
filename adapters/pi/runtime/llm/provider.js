// provider.js — registers the catalog target a `pi-code --llm` launch, or a
// `cct llm test --harness pi` run, names (#400 FR-22, D11; slice S7, #562;
// the owner's ruling of 2026-12-01: a one-launch extension).
//
// The launch passes the provider in CCT_PI_PROVIDER, as JSON: names and a
// URL, never a secret.
//   id           cct-<binding>
//   baseUrl      the endpoint
//   api          anthropic-messages | openai-responses | openai-completions
//   apiKey       "$VAR", which Pi reads from the named variable, or a
//                placeholder for an endpoint that takes no credential (Pi
//                runs no model without a key)
//   authHeader   true for a Bearer token on anthropic-messages, where Pi
//                otherwise sends the key as x-api-key
//   model        the remote model; maxTokens, reasoning and input describe it
// The variable is removed from the process once read, so no command Pi runs
// inherits it. A launch without --llm loads none of this.
//
// Pi gives a models.json model maxTokens 16384 and contextWindow 128000 when
// it declares none (docs/models.md); a registered one gets no default, and
// went out with no max_tokens at all, which Anthropic's API refuses (the S7
// capture). So Pi's own defaults stand in for what the catalog leaves out.
//
// The target is also recorded for the process, under CATALOG_PROVIDER_KEY,
// so that CCT's child sessions (agents/child-session.ts) run a subagent of an
// --llm session on the same target (the owner's ruling of 2026-12-04): the
// JSON above, the provider id and model, the credential's variable name,
// and this file's path. Names and a URL, never a secret.
import { fileURLToPath } from "node:url";

const PI_DEFAULT_MAX_TOKENS = 16384;
const PI_DEFAULT_CONTEXT_WINDOW = 128000;
export const CATALOG_PROVIDER_KEY = Symbol.for("cct.pi.catalogProvider");

export default function (pi) {
  const raw = process.env.CCT_PI_PROVIDER;
  if (!raw) return;
  delete process.env.CCT_PI_PROVIDER;
  const p = JSON.parse(raw);
  globalThis[CATALOG_PROVIDER_KEY] = Object.freeze({
    json: raw, id: p.id, model: p.model,
    keyEnv: typeof p.apiKey === "string" && p.apiKey.startsWith("$") ? p.apiKey.slice(1) : null,
    extension: fileURLToPath(import.meta.url),
  });
  const model = { id: p.model, name: p.model, reasoning: Boolean(p.reasoning), input: p.input || ["text"],
    cost: { input: 0, output: 0, cacheRead: 0, cacheWrite: 0 },
    contextWindow: p.contextWindow || PI_DEFAULT_CONTEXT_WINDOW, maxTokens: p.maxTokens || PI_DEFAULT_MAX_TOKENS };
  const config = { baseUrl: p.baseUrl, api: p.api, apiKey: p.apiKey, models: [model] };
  if (p.authHeader) config.authHeader = true;
  pi.registerProvider(p.id, config);
}
