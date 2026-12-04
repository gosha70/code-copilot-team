// guard.js — the guard `cct llm test --harness pi` gives Pi (#400 FR-15;
// slice S7, #562; the owner's rulings of 2026-12-01). The endpoint under
// test answers as the model, and could ask for more than the canary's one
// command: this lets that command through the bash tool and blocks every
// other tool call, and after a number of turns in which the endpoint asked
// for a tool writes a marker and aborts the run, since Pi has no turn limit
// of its own a print-mode run exposes. Only those turns count: Pi retries a
// failed request as a new run of its own, whose turns are not the
// endpoint's asking (verification/pi-probe-capture.md, error-after-tool).
//
// The probe passes it in CCT_PI_GUARD, as JSON: {dir, command, message,
// turns}. Each call is logged to <dir>/guard-calls.jsonl; the stop writes
// <dir>/turn-limit. An error in a tool_call handler blocks the call too, so
// a guard that cannot log never lets a call through. Loading writes
// <dir>/guard-loaded, so the probe can tell a run the guard never watched
// (the owner's ruling of 2026-12-04).
import { appendFileSync, writeFileSync } from "node:fs";
import { join } from "node:path";

export default function (pi) {
  const raw = process.env.CCT_PI_GUARD;
  if (!raw) return;
  delete process.env.CCT_PI_GUARD;
  const guard = JSON.parse(raw);
  writeFileSync(join(guard.dir, "guard-loaded"), "loaded\n");
  let toolTurns = 0;
  pi.on("turn_end", async (event) => {
    if (event && Array.isArray(event.toolResults) && event.toolResults.length > 0) toolTurns += 1;
  });
  pi.on("turn_start", async (_event, ctx) => {
    if (toolTurns >= guard.turns) {
      writeFileSync(join(guard.dir, "turn-limit"), "stopped\n");
      ctx.abort();
    }
  });
  pi.on("tool_call", async (event) => {
    appendFileSync(join(guard.dir, "guard-calls.jsonl"), JSON.stringify({ tool: event.toolName, input: event.input }) + "\n");
    if (event.toolName === "bash" && event.input && event.input.command === guard.command) return undefined;
    return { block: true, reason: guard.message };
  });
}
