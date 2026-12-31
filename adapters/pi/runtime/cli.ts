/**
 * Diagnostic CLI for pi-code (spec FR-004/FR-029, T1.6; authored).
 *
 * Backs `pi-code doctor | config | config explain <key> | features`, each with
 * `--json`. It runs OUTSIDE a Pi session, which has one consequence worth
 * stating plainly: Pi's `isProjectTrusted()` is unavailable here, so project
 * configuration is resolved as untrusted (C-3 fail closed). Reported output
 * therefore shows the global/profile view; a live session may resolve
 * additional project layers once trust is positively established. Every
 * surface says so rather than letting the reader assume otherwise.
 *
 * Values are always redacted through the loader's redaction path — this
 * output is pasted into issues.
 */

import * as fs from "node:fs";
import * as path from "node:path";

import {
  configFileErrors,
  explainKey,
  loadLayeredConfig,
  redactedConfig,
} from "./config/loader.ts";
import { CONFIG_SCHEMA_VERSION } from "./config/migrate.ts";
import { seedCapabilities } from "./capabilities.ts";
import { continuityReport } from "./workflow/continuity.ts";
import {
  discardWorktree,
  primaryRepoRoot,
  provisionWorktree,
} from "./agents/worktree-lifecycle.ts";
import { readReport } from "./agents/team-commands.ts";
import { resolveScrubPolicy, scrubEnv } from "./policy/env-scrub.ts";
import { cctHomePath } from "./config/home.ts";
import { projectFileStates, projectWarnings } from "./config/project.ts";

export interface CliResult {
  out: string;
  code: number;
}

export interface CliOptions {
  argv: string[];
  cwd: string;
  globalDir: string;
  runtimeEntry?: string | null;
  /** Trust is unknowable outside a session; kept injectable for tests. */
  trusted?: boolean;
}

const TRUST_NOTE =
  "project config resolved as UNTRUSTED: pi-code diagnostics run outside a Pi " +
  "session, where isProjectTrusted() is unavailable (fail-closed, C-3)";

function load(opts: CliOptions) {
  return loadLayeredConfig({
    globalDir: opts.globalDir,
    projectDir: opts.cwd,
    trusted: opts.trusted === true,
    profile: process.env.CCT_PROFILE ?? "disciplined",
    noProjectConfig: process.env.CCT_NO_PROJECT_CONFIG === "1",
  });
}

function jsonOut(value: unknown): string {
  return JSON.stringify(value, null, 2);
}

function doctor(opts: CliOptions, json: boolean): CliResult {
  const cfg = load(opts);
  const caps = seedCapabilities();
  const askRes = String(
    cfg.resolved.get("headless.ask_resolution")?.value ?? "deny",
  );
  const unattended = {
    // The `unattended` profile (US1) is selectable; "active" when it is in the
    // resolved chain or headless asks already resolve to allow.
    posture:
      cfg.profileChain.includes("unattended") || askRes === "allow"
        ? "active"
        : "available",
    ask_resolution: askRes,
    // The cooldown-resume supervisor (US4) is a repo tool
    // (scripts/cooldown-supervisor.sh); report "available" only when it is
    // actually present relative to the runtime, else "unavailable" (e.g. a
    // managed install that does not bundle it) — never fabricated.
    cooldown_resume: supervisorPresent(opts) ? "available" : "unavailable",
  };
  const runtimeOk = Boolean(
    opts.runtimeEntry && fs.existsSync(opts.runtimeEntry),
  );
  const checks = [
    {
      name: "enforcement runtime",
      ok: runtimeOk,
      detail: opts.runtimeEntry ?? "<not installed>",
    },
    {
      name: "configuration",
      ok: cfg.errors.length === 0,
      detail: `${cfg.loadedFiles.length} file(s) loaded`,
    },
    { name: "config schema", ok: true, detail: `v${CONFIG_SCHEMA_VERSION}` },
    {
      name: "capabilities",
      ok: true,
      detail: `${caps.filter((c) => c.runtime_status === "enabled").length}/${caps.length} enabled`,
    },
  ];
  const code = checks.every((c) => c.ok) && cfg.errors.length === 0 ? 0 : 1;
  // Where the project's Pi files are read from, and what needs attention
  // (#460 FR-7). Warnings, not failures: they never change the exit code.
  const project = {
    files: projectFileStates(opts.cwd),
    warnings: projectWarnings(opts.cwd),
  };

  if (json) {
    return {
      out: jsonOut({
        checks,
        profileChain: cfg.profileChain,
        loadedFiles: cfg.loadedFiles,
        ignoredFiles: cfg.ignoredFiles,
        migrations: cfg.migrations,
        warnings: cfg.warnings,
        errors: cfg.errors,
        trustNote: TRUST_NOTE,
        unattended,
        project,
      }),
      code,
    };
  }

  const lines = ["=== pi-code doctor ==="];
  for (const c of checks)
    lines.push(`[${c.ok ? "ok" : "fail"}]   ${c.name}: ${c.detail}`);
  lines.push(`profile chain: ${cfg.profileChain.join(" -> ") || "<none>"}`);
  for (const f of cfg.ignoredFiles) lines.push(`[skip] ${f.file}: ${f.reason}`);
  for (const m of cfg.migrations) {
    for (const n of m.notes)
      lines.push(`[migrated] ${m.file}: v${n.from}->v${n.to}: ${n.change}`);
  }
  for (const w of cfg.warnings) lines.push(`warning: ${w}`);
  for (const e of cfg.errors) lines.push(`error: ${e}`);
  for (const f of project.files)
    if (f.source !== "absent") lines.push(`project ${f.kind}: ${f.path} (${f.source})`);
  for (const w of project.warnings) lines.push(`[warn] ${w}`);
  lines.push(
    `unattended: posture ${unattended.posture} (ask_resolution=${unattended.ask_resolution}); ` +
      `cooldown-resume: ${unattended.cooldown_resume}`,
  );
  lines.push(`note: ${TRUST_NOTE}`);
  return { out: lines.join("\n"), code };
}

function configCheck(opts: CliOptions): CliResult {
  const errors = configFileErrors({
    globalDir: opts.globalDir,
    projectDir: opts.cwd,
    noProjectConfig: process.env.CCT_NO_PROJECT_CONFIG === "1",
  });
  return { out: errors.join("\n"), code: errors.length === 0 ? 0 : 78 };
}

function config(opts: CliOptions, json: boolean): CliResult {
  const cfg = load(opts);
  const redacted = redactedConfig(cfg);
  if (json) {
    return {
      out: jsonOut({
        configVersion: cfg.configVersion,
        profileChain: cfg.profileChain,
        config: redacted,
        loadedFiles: cfg.loadedFiles,
        trustNote: TRUST_NOTE,
      }),
      code: 0,
    };
  }
  const lines = [`# resolved configuration (v${cfg.configVersion}, redacted)`];
  lines.push(`# profile chain: ${cfg.profileChain.join(" -> ") || "<none>"}`);
  lines.push(`# ${TRUST_NOTE}`);
  const walk = (obj: { [k: string]: unknown }, prefix: string): void => {
    for (const key of Object.keys(obj).sort()) {
      const v = obj[key];
      const dotted = prefix ? `${prefix}.${key}` : key;
      if (v && typeof v === "object" && !Array.isArray(v))
        walk(v as { [k: string]: unknown }, dotted);
      else lines.push(`${dotted} = ${JSON.stringify(v)}`);
    }
  };
  walk(redacted, "");
  return { out: lines.join("\n"), code: 0 };
}

function explain(
  opts: CliOptions,
  key: string | undefined,
  json: boolean,
): CliResult {
  if (!key) {
    return {
      out: "usage: pi-code config explain <key>   (e.g. security.fail_closed)",
      code: 64,
    };
  }
  const cfg = load(opts);
  const resolved = cfg.resolved.get(key);
  if (!resolved) {
    const known = [...cfg.resolved.keys()].sort().slice(0, 15).join(", ");
    return {
      out: json
        ? jsonOut({ key, found: false, knownKeysSample: known.split(", ") })
        : `key '${key}' is not set by any layer.\nknown keys (sample): ${known}`,
      code: 1,
    };
  }
  if (json) {
    // Sensitive keys redact here too: the text path goes through explainKey's
    // redaction, and --json must never be the surface that leaks the value.
    const value = resolved.sensitive ? "<redacted>" : resolved.value;
    const history = resolved.history.map((h) =>
      resolved.sensitive ? { ...h, value: "<redacted>" } : h,
    );
    return {
      out: jsonOut({
        key,
        found: true,
        value,
        sensitive: resolved.sensitive,
        history,
        trustNote: TRUST_NOTE,
      }),
      code: 0,
    };
  }
  return { out: explainKey(cfg, key), code: 0 };
}

function features(json: boolean): CliResult {
  const caps = seedCapabilities();
  if (json) return { out: jsonOut({ capabilities: caps }), code: 0 };
  const lines = ["=== capabilities ==="];
  const width = Math.max(...caps.map((c) => c.id.length));
  for (const c of caps) {
    lines.push(
      `${c.id.padEnd(width)}  ${c.runtime_status.padEnd(13)} ${c.implementation_kind}` +
        (c.reason ? `\n${" ".repeat(width + 2)}  reason: ${c.reason}` : ""),
    );
  }
  return { out: lines.join("\n"), code: 0 };
}

/**
 * Resource provenance (T2.5): report which source supplied each generated
 * skill and prompt, read from the `provenance.json` the generator emits
 * alongside the resources. Answers "where did this skill come from?" without
 * guessing — the manifest is authoritative.
 */
function resources(opts: CliOptions, json: boolean): CliResult {
  let manifest: {
    skills?: Record<string, string>;
    prompts?: Record<string, string>;
  } | null = null;
  let source: string | null = null;
  for (const dir of [
    process.env.CCT_HOME ? path.join(process.env.CCT_HOME, "pi") : null,
    opts.runtimeEntry ? path.dirname(path.dirname(opts.runtimeEntry)) : null,
  ]) {
    if (!dir) continue;
    const file = path.join(dir, "resources", "provenance.json");
    if (!fs.existsSync(file)) continue;
    try {
      manifest = JSON.parse(fs.readFileSync(file, "utf8"));
      source = file;
      break;
    } catch {
      /* try the next candidate */
    }
  }
  if (!manifest) {
    const msg =
      "no resource provenance manifest found (run scripts/generate.sh)";
    return {
      out: json ? jsonOut({ found: false, message: msg }) : msg,
      code: 1,
    };
  }
  if (json)
    return { out: jsonOut({ found: true, source, ...manifest }), code: 0 };
  const lines = [`# resource provenance (from ${source})`];
  for (const kind of ["skills", "prompts"] as const) {
    const entries = manifest[kind] ?? {};
    lines.push(`\n[${kind}]`);
    for (const name of Object.keys(entries).sort())
      lines.push(`${name} <- ${entries[name]}`);
  }
  return { out: lines.join("\n"), code: 0 };
}

/**
 * A self-contained, redacted snapshot of the resolved configuration (NFR-003,
 * T1.8). Unlike `config`, which is a human-readable dump, `export` emits a
 * portable artifact — TOML by default (round-trips back through the loader),
 * or a JSON document with provenance — carrying its own header so a reader
 * knows it is redacted and untrusted. Intended for issues, config review, and
 * pinning. Redaction is inherited from redactedConfig(), so a sensitive value
 * can never reach this surface; the leak sweep covers it alongside the rest.
 */
function exportConfig(opts: CliOptions, json: boolean): CliResult {
  const cfg = load(opts);
  const redacted = redactedConfig(cfg);
  if (json) {
    return {
      out: jsonOut({
        exportedBy: "pi-code export",
        configVersion: cfg.configVersion,
        profileChain: cfg.profileChain,
        loadedFiles: cfg.loadedFiles,
        redacted: true,
        trustNote: TRUST_NOTE,
        config: redacted,
      }),
      code: 0,
    };
  }
  const toml: string[] = [
    "# CCT resolved configuration export (redacted).",
    `# schema version: ${cfg.configVersion}`,
    `# profile chain: ${cfg.profileChain.join(" -> ") || "<none>"}`,
    `# ${TRUST_NOTE}`,
    `config_version = ${cfg.configVersion}`,
    "",
  ];
  const scalars: string[] = [];
  const tables: string[] = [];
  const tomlValue = (v: unknown): string => JSON.stringify(v);
  const walk = (obj: { [k: string]: unknown }, prefix: string): void => {
    const leaves = Object.keys(obj)
      .filter(
        (k) =>
          !(obj[k] && typeof obj[k] === "object" && !Array.isArray(obj[k])),
      )
      .sort();
    const subs = Object.keys(obj)
      .filter(
        (k) => obj[k] && typeof obj[k] === "object" && !Array.isArray(obj[k]),
      )
      .sort();
    if (prefix && leaves.length) {
      tables.push(`\n[${prefix}]`);
      for (const k of leaves) tables.push(`${k} = ${tomlValue(obj[k])}`);
    } else if (!prefix) {
      for (const k of leaves) scalars.push(`${k} = ${tomlValue(obj[k])}`);
    }
    for (const k of subs)
      walk(obj[k] as { [k: string]: unknown }, prefix ? `${prefix}.${k}` : k);
  };
  walk(redacted, "");
  return {
    out: [...toml, ...scalars, ...tables].join("\n").trimEnd() + "\n",
    code: 0,
  };
}

// Package identity (constants — a single home for the strings that cross the
// runtime/launcher/registry boundary).
const PKG_NAME = "code-copilot-team-pi";
const PKG_SOURCE = "git:github.com/gosha70/code-copilot-team";
const SBOM_ARTIFACT = "adapters/pi/sbom.cdx.json";
const CAP_AUTHORITY = "shared/capabilities/COMPATIBILITY.md";

/**
 * The package version. `CCT_VERSION` (set by the pi-code launcher from
 * PI_CODE_VERSION) is AUTHORITATIVE — in a managed install package.json is not
 * present. The package.json read is a dev/repo-checkout fallback ONLY (guarded
 * so a managed install never depends on it); else "unknown".
 */
function resolveVersion(opts: CliOptions): string {
  const env = process.env.CCT_VERSION;
  if (env && env.trim()) return env.trim();
  const adapterDir = opts.runtimeEntry
    ? path.dirname(path.dirname(opts.runtimeEntry))
    : null;
  if (adapterDir) {
    try {
      const pkg = JSON.parse(
        fs.readFileSync(path.join(adapterDir, "package.json"), "utf8"),
      );
      if (typeof pkg.version === "string" && pkg.version) return pkg.version;
    } catch {
      // not a repo checkout (managed install) — env is authoritative there
    }
  }
  return "unknown";
}

/**
 * Is the cooldown-resume supervisor (US4) present? It is a top-level repo tool
 * (scripts/cooldown-supervisor.sh), not bundled into a managed Pi install, so
 * detect it relative to the runtime and report honestly.
 */
function supervisorPresent(opts: CliOptions): boolean {
  if (!opts.runtimeEntry) return false;
  // <repo>/adapters/pi/runtime/index.ts -> up 3 -> <repo>
  const repoRoot = path.dirname(
    path.dirname(path.dirname(path.dirname(opts.runtimeEntry))),
  );
  try {
    return fs.existsSync(
      path.join(repoRoot, "scripts", "cooldown-supervisor.sh"),
    );
  } catch {
    return false;
  }
}

/**
 * `pi-code provenance` (FU-2, FR-027) — a read-only report composing existing
 * surfaces (version + install identity + capability/trust posture). Fields the
 * runtime cannot obtain (checksum, the full SBOM, and the security-level
 * classification — which lives in the catalog/COMPATIBILITY.md, not bundled at
 * runtime) are reported absent with a pointer to the authority, never fabricated.
 */
function provenance(opts: CliOptions, json: boolean): CliResult {
  const version = resolveVersion(opts);
  const caps = seedCapabilities();
  const byStatus: Record<string, number> = {};
  for (const c of caps)
    byStatus[c.runtime_status] = (byStatus[c.runtime_status] ?? 0) + 1;
  const trust = opts.trusted === true ? "trusted" : "untrusted";
  const profile = process.env.CCT_PROFILE ?? "disciplined";

  if (json) {
    return {
      out: jsonOut({
        package: { name: PKG_NAME, version },
        source: PKG_SOURCE,
        scope: { profile, trust },
        dependencies: { runtime: "none" },
        capabilities: {
          total: caps.length,
          by_status: byStatus,
          authority: CAP_AUTHORITY,
        },
        security: { available: false, authority: CAP_AUTHORITY },
        checksum: null,
        sbom: { available: false, release_artifact: SBOM_ARTIFACT },
      }),
      code: 0,
    };
  }

  const statusSummary = Object.keys(byStatus)
    .sort()
    .map((s) => `${byStatus[s]} ${s}`)
    .join(" · ");
  return {
    out: [
      "=== provenance ===",
      `package:      ${PKG_NAME} ${version}`,
      `source:       ${PKG_SOURCE}`,
      `scope:        ${profile} · trust: ${trust}`,
      `dependencies: runtime: none (build-only devDeps in the SBOM)`,
      `capabilities: ${caps.length} total · ${statusSummary}  (authority: ${CAP_AUTHORITY})`,
      `security:     classification in ${CAP_AUTHORITY} (not bundled at runtime)`,
      `checksum:     (not available at runtime — see the release SHA256SUMS)`,
      `sbom:         ${SBOM_ARTIFACT} (release artifact)`,
    ].join("\n"),
    code: 0,
  };
}

/**
 * `pi-code continuity` (US3, FR-9/FR-10/FR-13) — report the durable state a
 * resumed or supervised session re-reads: SDD tasks, the Pi checkpoint, and the
 * auto-build ledger. Each source is present/missing/corrupt from disk (never
 * fabricated); Pi native compaction stays degraded (no PreCompact hook).
 */
function continuity(opts: CliOptions, json: boolean): CliResult {
  const report = continuityReport(opts.cwd);
  if (json) {
    return { out: jsonOut(report), code: 0 };
  }
  const lines = [
    "=== pi-code continuity ===",
    `feature: ${report.featureId ?? "<none>"}`,
  ];
  for (const src of report.sources)
    lines.push(`[${src.status}] ${src.name}: ${src.detail} (${src.path})`);
  lines.push(
    `compaction: ${report.compaction.native ? "native" : "degraded"} — ${report.compaction.mechanism}`,
  );
  return { out: lines.join("\n"), code: 0 };
}

/**
 * Parse `worktree` argv (flag VALUES are not `--`-prefixed, so runCli's naive
 * positional split is unsafe here — parse explicitly). `--force` and
 * `--check-config` are booleans.
 */
function parseWorktreeArgs(argv: string[]): {
  pos: string[];
  flags: Record<string, string>;
  force: boolean;
  checkConfig: boolean;
} {
  const pos: string[] = [];
  const flags: Record<string, string> = {};
  let force = false;
  let checkConfig = false;
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i];
    if (a === "--json") continue;
    if (a === "--force") {
      force = true;
      continue;
    }
    if (a === "--check-config") {
      checkConfig = true;
      continue;
    }
    if (a.startsWith("--")) {
      const next = argv[i + 1];
      flags[a.slice(2)] = next && !next.startsWith("--") ? argv[++i] : "";
    } else {
      pos.push(a);
    }
  }
  return { pos, flags, force, checkConfig };
}

const WORKTREE_USAGE =
  "usage: pi-code worktree create <workerId> --branch <branch> " +
  "[--base <ref>] [--path <dir>] [--tasks a,b] [--areas x,y] [--feature <id>] [--check-config]\n" +
  "       pi-code worktree discard <workerId> --base <commit>\n" +
  "note: list / cleanup / reconcile are in-session commands (/cct:worktree ...)";

/**
 * `pi-code worktree create` (FR-1/FR-3/FR-5, T7.3 wiring) — provision a worker
 * worktree + ledger record BEFORE the worker Pi is spawned, then print the
 * resolved worktree path so the driver can launch the worker with that `cwd`.
 * Runs the manager's validated create under the repo-scoped ledger lock; a
 * protected branch / out-of-root / overlapping request is refused with no side
 * effect. Diagnostics only: this never starts a session.
 */
function worktree(opts: CliOptions, json: boolean): CliResult {
  const { pos, flags, checkConfig } = parseWorktreeArgs(opts.argv);
  const action = pos[1] ?? "";
  const workerId = pos[2] ?? "";
  const branch = flags.branch ?? "";
  const complete =
    action === "create"
      ? workerId && branch
      : action === "discard" && workerId && flags.base;
  if (!complete) {
    return { out: WORKTREE_USAGE, code: 64 };
  }
  // Use the PRIMARY repo root (the checkout that owns .cct/worktrees.json), not
  // gitToplevel — invoked from inside a linked worker worktree, gitToplevel would
  // return that worker and split the ledger (bypassing the primary's overlap
  // checks). primaryRepoRoot resolves the shared .git common dir's parent.
  const repoRoot = primaryRepoRoot(opts.cwd);
  if (!repoRoot) {
    return {
      out: json
        ? jsonOut({ ok: false, reason: "not a git repository" })
        : `error: not a git repository: ${opts.cwd}`,
      code: 69,
    };
  }
  if (action === "discard") {
    const res = discardWorktree(repoRoot, workerId, flags.base, {
      mode: "print",
    });
    return {
      out: json
        ? jsonOut({ ok: res.ok, reason: res.reason })
        : res.ok
          ? `discarded worker '${workerId}'`
          : `error: ${res.reason ?? "discard failed"}`,
      code: res.ok ? 0 : 1,
    };
  }
  const list = (s?: string): string[] =>
    s
      ? s
          .split(/[,\s]+/)
          .map((x) => x.trim())
          .filter(Boolean)
      : [];
  const res = provisionWorktree(
    repoRoot,
    {
      workerId,
      branch,
      base: flags.base || undefined,
      worktreePath: flags.path || undefined,
      tasks: list(flags.tasks),
      areas: list(flags.areas),
      featureId: flags.feature || null,
    },
    {
      mode: "print",
      now: new Date().toISOString(),
      check: checkConfig
        ? (worktreePath) =>
            configFileErrors({
              globalDir: opts.globalDir,
              projectDir: worktreePath,
            }).map((e) =>
              e.startsWith(worktreePath + path.sep)
                ? e.slice(worktreePath.length + 1)
                : e,
            )
        : undefined,
    },
  );
  if (res.refused && !json) {
    return {
      out: [
        ...(res.errors ?? []),
        res.reason
          ? `rollback is incomplete: ${res.reason}`
          : "the worktree and branch made for this worker were removed",
      ].join("\n"),
      code: 78,
    };
  }
  if (!res.ok) {
    const msg = (res.errors ?? []).join("; ") || res.reason || "create failed";
    return {
      out: json
        ? jsonOut({ ok: false, errors: res.errors, reason: res.reason })
        : `error: ${msg}`,
      code: res.refused ? 78 : 1,
    };
  }
  // Success: print ONLY the path (text mode) so a driver can capture it.
  return {
    out: json
      ? jsonOut({ ok: true, workerId, branch, path: res.path })
      : (res.path ?? ""),
    code: 0,
  };
}

/**
 * `pi-code team status|synthesize [--json]` (Slice A of #174) — READ-ONLY. It
 * renders whenever a valid team ledger exists at the canonical root, regardless
 * of the (out-of-session, project-untrusted) `agents.teams_enabled`. `--json`
 * adds `enabled: "true" | "unknown"` (never an authoritative `false` — a
 * project-scoped opt-in is unobservable out of session) + the CLI trust note.
 */
function team(
  opts: CliOptions,
  positional: string[],
  json: boolean,
): CliResult {
  const sub = (positional[1] ?? "status").toLowerCase();
  if (sub !== "status" && sub !== "synthesize") {
    return { out: "usage: pi-code team status|synthesize [--json]", code: 64 };
  }
  const base = readReport({ cwd: opts.cwd }, sub === "synthesize", json);
  if (!json) return base;
  const cfg = load(opts);
  const enabled =
    cfg.resolved.get("agents.teams_enabled")?.value === true
      ? "true"
      : "unknown";
  let report: unknown;
  try {
    report = JSON.parse(base.out);
  } catch {
    report = { raw: base.out };
  }
  return {
    out: jsonOut({ enabled, trustNote: TRUST_NOTE, report }),
    code: base.code,
  };
}

const ENV_USAGE = "usage: pi-code env scrub-list [--json]";

/**
 * `pi-code env scrub-list` (#173, FR-4) — the env names the launcher must
 * unset before the worktree-run worker handoff, computed by the SAME
 * scrubEnv/resolveScrubPolicy the runtime uses (single pattern source).
 * This CLI resolves project config as UNTRUSTED (C-3), so the policy here is
 * global/env/cli-scope by construction — a repo-local opt-out or keep never
 * reaches this boundary. Read-only; prints names one per line (empty when
 * scrubbing is disabled), or JSON with the enabled flag + trust note.
 */
function envCmd(
  opts: CliOptions,
  positional: string[],
  json: boolean,
): CliResult {
  if ((positional[1] ?? "") !== "scrub-list") {
    return { out: ENV_USAGE, code: 64 };
  }
  const cfg = load(opts);
  const { enabled, disabledBy, policy } = resolveScrubPolicy(cfg.resolved);
  const names = enabled ? scrubEnv(process.env, policy).removed : [];
  if (json) {
    return {
      out: jsonOut({ enabled, disabledBy, names, trustNote: TRUST_NOTE }),
      code: 0,
    };
  }
  // Text mode is the launcher protocol: names one per line, or an explicit
  // disabled marker. The marker embeds '=' because an environment variable
  // NAME can never contain '=' (execve environ format) — so no env var,
  // however hostile its name, can forge or shadow this line (a '#'-prefixed
  // marker would be forgeable: names may contain '#').
  if (!enabled) {
    return { out: `=disabled=${disabledBy ?? "config"}`, code: 0 };
  }
  return { out: names.join("\n"), code: 0 };
}

export function runCli(opts: CliOptions): CliResult {
  const args = [...opts.argv];
  const json = args.includes("--json");
  const positional = args.filter((a) => !a.startsWith("--"));
  const command = positional[0] ?? "doctor";

  switch (command) {
    case "doctor":
      return doctor(opts, json);
    case "config":
      return positional[1] === "explain"
        ? explain(opts, positional[2], json)
        : config(opts, json);
    case "config-check":
      return configCheck(opts);
    case "features":
      return features(json);
    case "export":
      return exportConfig(opts, json);
    case "resources":
      return resources(opts, json);
    case "provenance":
      return provenance(opts, json);
    case "continuity":
      return continuity(opts, json);
    case "worktree":
      return worktree(opts, json);
    case "team":
      return team(opts, positional, json);
    case "env":
      return envCmd(opts, positional, json);
    default:
      return {
        out: `unknown command '${command}' (expected: doctor | config | config explain <key> | config-check | features | export | resources | provenance | continuity | worktree | team | env scrub-list)`,
        code: 64,
      };
  }
}

/** Entry point used by the launcher. */
export function main(argv: string[]): CliResult {
  return runCli({
    argv,
    cwd: process.env.CCT_CLI_CWD ?? process.cwd(),
    globalDir: path.dirname(cctHomePath("config.toml")),
    runtimeEntry: process.env.CCT_RUNTIME_ENTRY ?? null,
  });
}

// Executed directly by `pi-code` (node --experimental-strip-types cli.ts ...).
if (process.argv[1] && process.argv[1].endsWith("cli.ts")) {
  if (process.argv[2] === "worktree") {
    for (const s of ["SIGINT", "SIGTERM", "SIGHUP"] as const)
      process.on(s, () => {});
  }
  const result = main(process.argv.slice(2));
  process.stdout.write(result.out + "\n");
  process.exit(result.code);
}
