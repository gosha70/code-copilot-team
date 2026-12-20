/**
 * Security audit log (spec C-9 / NFR-015; authored).
 *
 * Appends JSONL records for security-relevant decisions: decision, rule,
 * origin, actor, timestamp, runtime mode, override. Secrets never enter
 * records (values are rule names + paths/commands, never file contents
 * or credentials). Location: <CCT_HOME>/pi/audit.log (user scope).
 */

import * as fs from "node:fs";
import * as path from "node:path";
import { cctHomePath, unmigrated } from "../config/home.ts";

export interface AuditRecord {
  ts: string;
  mode: string; // tui | print | json | rpc | unknown
  actor: string; // e.g. "tool_call:bash"
  decision: string; // deny | ask->deny | block | skipped-unsupported | ...
  rule: string | null;
  subject: string; // path or normalized command (truncated)
  origin: string; // permissions | protected-path | sdd-gate | security-floor | trust | shell-hook
}

/** Modes the launcher may report via CCT_PI_MODE. */
export const PI_MODES = ["tui", "print", "json", "rpc"] as const;

/**
 * Resolve the audit mode label (T5.4). CCT_PI_MODE — set by the launcher from
 * the Pi invocation flags — is authoritative. When absent/invalid (e.g. the
 * runtime is run without the launcher), fall back to the prior two-value label.
 * Reporting only: never affects an allow/deny decision.
 */
export function resolveAuditMode(interactive: boolean): string {
  const m = process.env.CCT_PI_MODE;
  if (m && (PI_MODES as readonly string[]).includes(m)) return m;
  return interactive ? "tui" : "headless";
}

export function auditLogPath(): string {
  return cctHomePath(path.join("pi", "audit.log"));
}

export function audit(record: Omit<AuditRecord, "ts">): void {
  try {
    const file = auditLogPath();
    // The log is still in the old home (#594): one begun here would split it.
    if (unmigrated(file) !== null) return;
    fs.mkdirSync(path.dirname(file), { recursive: true });
    const full: AuditRecord = {
      ts: new Date().toISOString(),
      ...record,
      subject: record.subject.slice(0, 400),
    };
    fs.appendFileSync(file, JSON.stringify(full) + "\n");
  } catch {
    /* auditing must never crash enforcement; doctor reports write failures */
  }
}
