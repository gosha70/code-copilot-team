/**
 * Layered CCT configuration loader with provenance (spec FR-004/FR-004a).
 *
 * Ordinary precedence (lowest → highest):
 *   defaults < profile chain < global < trusted project
 *   < trusted project-local < env < cli < session
 *
 * Protected security settings route through the monotonic floor engine
 * (floor.ts): trusted project layers may only strengthen; relaxation is
 * accepted only from user-controlled layers and always recorded.
 *
 * Trust contract: project layers are read ONLY when `trusted === true`
 * (in-process Pi trust resolution — FR-004a). Unknown/deferred trust is
 * untrusted. Ignored files are reported, never silently dropped.
 */

import * as fs from "node:fs";
import * as path from "node:path";
import { parseToml } from "./toml.ts";
import type { TomlTable, TomlValue } from "./toml.ts";
import { BUILTIN_PROFILES, resolveProfileChain } from "./profiles.ts";
import type { Profile } from "./profiles.ts";
import { buildImportedLayer } from "../policy/permission-profiles.ts";
import { applyFloorValue, isFloorPath } from "./floor.ts";
import {
  ENV_CLI_SETS_NAME,
  ENV_CONFIG_CARRIER_PREFIX,
} from "../policy/env-scrub.ts";
import { CONFIG_SCHEMA_VERSION, CONFIG_VERSION_KEY, migrateTable } from "./migrate.ts";
import { unmigratedNote } from "./home.ts";
import { newProjectPath, projectFileStates, type ProjectFileKind } from "./project.ts";
import type { MigrationNote } from "./migrate.ts";
import type { FloorDecision } from "./floor.ts";

export interface ProvenanceEntry {
  layer: string;
  source: string;
  value: TomlValue;
}

export interface ResolvedKey {
  path: string;
  value: TomlValue;
  layer: string;
  source: string;
  history: ProvenanceEntry[]; // overridden priors, oldest first
  sensitive: boolean;
  floor: boolean;
}

export interface LoadResult {
  config: TomlTable;
  resolved: Map<string, ResolvedKey>;
  profileChain: string[];
  loadedFiles: string[];
  ignoredFiles: { file: string; reason: string }[];
  floorDecisions: FloorDecision[];
  warnings: string[];
  errors: string[];
  /** Schema version this runtime resolved the configuration at. */
  configVersion: number;
  /** Migrations applied while reading files, per file. */
  migrations: { file: string; notes: MigrationNote[] }[];
}

export interface LoadOptions {
  globalDir: string; // the CCT home: ${CCT_HOME:-~/.cct} (#411), resolved by the caller
  projectDir: string; // project root
  trusted: boolean; // in-process Pi trust resolution result
  profile: string;
  profiles?: { [name: string]: Profile };
  env?: { [k: string]: string | undefined };
  cliSets?: string[]; // ["a.b=v", ...] from pi-code --set
  noProjectConfig?: boolean; // pi-code --no-project-config / --global
}

const SENSITIVE_KEY = /(token|secret|password|api[_-]?key|credential|private[_-]?key)/i;

export const BUILTIN_DEFAULTS: TomlTable = {
  workflow: { sdd: { enabled: true, mode: "enforced" } },
  security: {
    fail_closed: true,
    deny_network: false,
    sandbox_required: false,
    allow_package_install: true,
    allow_secret_paths: false,
    protected_paths: [".env", ".git/config", "**/*.pem", "**/id_rsa*"],
    denied_commands: ["git push --force", "git reset --hard", "rm -rf /"],
    env_scrub: true,
    env_scrub_keep: [],
    env_scrub_extra: [],
  },
  review: { mandatory: false, after_phase: true, allow_recursive: false },
  verification: { on_stop: false, required: [] },
  headless: { ask_resolution: "deny" },
  limits: { timeout_sec: 900, max_review_rounds: 5 },
  session: { ephemeral: false },
  integrations: { mcp: { enabled: false } },
  // Per-phase policy (FR-008, T4.3). RESOLVED AND REPORTED, not enforced:
  // `model` "inherit" means no override — actual per-phase model/thinking
  // routing re-spawns the session and lands with cct-agents (Phase 7); live
  // per-phase permission switching lands with Phase 5. `permissions` here is a
  // named posture reported by status/doctor, not fed to the permission engine.
  phases: {
    research: { model: "inherit", thinking: "high", tools: ["read", "grep", "find", "ls"], skills: [], context: ["always"], permissions: "read-only" },
    plan: { model: "inherit", thinking: "high", tools: ["read", "grep", "find", "ls", "write"], skills: [], context: ["always"], permissions: "plan" },
    build: { model: "inherit", thinking: "medium", tools: ["read", "grep", "find", "ls", "write", "edit", "bash"], skills: [], context: ["always"], permissions: "build" },
    review: { model: "inherit", thinking: "high", tools: ["read", "grep", "find", "ls"], skills: [], context: ["always"], permissions: "read-only" },
  },
};

export function isSensitivePath(dotted: string): boolean {
  return SENSITIVE_KEY.test(dotted);
}

function isTable(v: TomlValue | undefined): v is TomlTable {
  return typeof v === "object" && v !== null && !Array.isArray(v);
}

function* leaves(table: TomlTable, prefix = ""): Generator<[string, TomlValue]> {
  for (const key of Object.keys(table)) {
    const dotted = prefix ? `${prefix}.${key}` : key;
    const value = table[key];
    if (isTable(value)) yield* leaves(value, dotted);
    else yield [dotted, value];
  }
}

function setPath(table: TomlTable, dotted: string, value: TomlValue): void {
  const parts = dotted.split(".");
  let node = table;
  for (const part of parts.slice(0, -1)) {
    if (!isTable(node[part])) node[part] = {};
    node = node[part] as TomlTable;
  }
  node[parts[parts.length - 1]] = value;
}

function coerceScalar(raw: string): TomlValue {
  if (raw === "true") return true;
  if (raw === "false") return false;
  if (/^[+-]?\d+$/.test(raw)) return parseInt(raw, 10);
  if (/^[+-]?\d+\.\d+$/.test(raw)) return parseFloat(raw);
  if (raw.startsWith("[") || raw.startsWith("{")) {
    try {
      return JSON.parse(raw) as TomlValue;
    } catch {
      /* fall through to string */
    }
  }
  return raw;
}

interface Layer {
  name: string;
  source: string;
  table: TomlTable;
}

function entryExists(file: string): boolean {
  try {
    fs.lstatSync(file);
    return true;
  } catch (e) {
    const code = (e as NodeJS.ErrnoException).code;
    return code !== "ENOENT" && code !== "ENOTDIR";
  }
}

function readConfigFile(file: string): TomlTable {
  if (!fs.statSync(file).isFile()) throw new Error("not a regular file");
  return parseToml(fs.readFileSync(file, "utf8"));
}

function readFailure(file: string, e: unknown): string {
  if ((e as NodeJS.ErrnoException).code === "ENOENT") return `${file}: a symlink whose target does not exist`;
  return `${file}: ${(e as Error).message}`;
}

function oldPlaceNote(file: string): string {
  return `${file} is in the old place, which is no longer read. Move it with: pi-code migrate`;
}

export function configFileErrors(opts: { globalDir: string; projectDir: string; noProjectConfig?: boolean }): string[] {
  const errors: string[] = [];
  const globalFile = path.join(opts.globalDir, "config.toml");
  const files = [globalFile];
  const globalNote = unmigratedNote(globalFile);
  if (globalNote !== null) errors.push(globalNote);
  if (!opts.noProjectConfig) {
    for (const state of projectFileStates(opts.projectDir)) {
      if (state.source === "legacy") errors.push(oldPlaceNote(state.path));
      else files.push(newProjectPath(opts.projectDir, state.kind));
    }
  }
  for (const file of files) {
    if (!entryExists(file)) continue;
    try {
      const migrated = migrateTable(readConfigFile(file));
      if (migrated.error !== null) errors.push(`${file}: ${migrated.error}`);
    } catch (e) {
      errors.push(readFailure(file, e));
    }
  }
  return errors;
}

export function loadLayeredConfig(opts: LoadOptions): LoadResult {
  const env = opts.env ?? process.env;
  const result: LoadResult = {
    config: {},
    resolved: new Map(),
    profileChain: [],
    loadedFiles: [],
    ignoredFiles: [],
    floorDecisions: [],
    warnings: [],
    errors: [],
    configVersion: CONFIG_SCHEMA_VERSION,
    migrations: [],
  };

  const layers: Layer[] = [
    { name: "defaults", source: "<built-in>", table: BUILTIN_DEFAULTS },
  ];

  // Profile chain (base-most first).
  try {
    const chain = resolveProfileChain(opts.profile, opts.profiles ?? BUILTIN_PROFILES);
    result.profileChain = chain.map((p) => p.name);
    // T5.2 (FR-009): reuse the Claude permission profile(s) named by the chain
    // (most-derived profile wins). The computed layer sits ABOVE defaults and
    // BELOW the profile chain, so imported denies union into the floor as the
    // base protective posture while the profile/user layers refine non-floor
    // lists or strengthen the floor further. Warnings/notEnforced are surfaced.
    let importNames: string[] = [];
    for (const p of chain) {
      if (p.importPermissions && p.importPermissions.length > 0) {
        importNames = p.importPermissions;
      }
    }
    if (importNames.length > 0) {
      const sec = BUILTIN_DEFAULTS.security;
      const baseSec =
        typeof sec === "object" && sec !== null && !Array.isArray(sec)
          ? sec
          : {};
      const base = {
        protectedPaths: Array.isArray(baseSec.protected_paths)
          ? (baseSec.protected_paths as string[])
          : [],
        deniedCommands: Array.isArray(baseSec.denied_commands)
          ? (baseSec.denied_commands as string[])
          : [],
      };
      const imported = buildImportedLayer(importNames, opts.globalDir, base);
      if (Object.keys(imported.table).length > 0) {
        layers.push({
          name: "imported",
          source: `<imported:${importNames.join(",")}>`,
          table: imported.table,
        });
      }
      for (const w of imported.warnings) result.warnings.push(w);
    }
    for (const p of chain) {
      layers.push({ name: "profile", source: `<profile:${p.name}>`, table: p.config });
    }
  } catch (e) {
    result.errors.push((e as Error).message);
  }

  // File layers.
  const fileLayer = (name: string, file: string, gate?: () => string | null): void => {
    if (!entryExists(file)) return;
    if (gate) {
      const reason = gate();
      if (reason !== null) {
        result.ignoredFiles.push({ file, reason });
        return;
      }
    }
    try {
      const parsed = readConfigFile(file);
      // Version and migrate before merging: an unreadable version must keep
      // the file out of the merge entirely rather than half-apply it (C-3).
      const migrated = migrateTable(parsed);
      if (migrated.error !== null) {
        result.errors.push(`${file}: ${migrated.error}`);
        result.ignoredFiles.push({ file, reason: migrated.error });
        return;
      }
      if (migrated.notes.length > 0) {
        result.migrations.push({ file, notes: migrated.notes });
        for (const n of migrated.notes) {
          result.warnings.push(`${file}: migrated v${n.from}->v${n.to}: ${n.change}`);
        }
      }
      const table = migrated.table;
      // File metadata, not configuration — keep it out of the resolved keys.
      delete table[CONFIG_VERSION_KEY];
      layers.push({ name, source: file, table });
      result.loadedFiles.push(file);
    } catch (e) {
      result.errors.push(readFailure(file, e));
    }
  };

  const globalFile = path.join(opts.globalDir, "config.toml");
  const globalNote = unmigratedNote(globalFile);
  if (globalNote !== null) result.errors.push(globalNote);
  fileLayer("global", globalFile);

  const projectGate = (): string | null => {
    if (opts.noProjectConfig) return "--no-project-config / --global set";
    if (!opts.trusted)
      return "project is not positively trusted (Pi project_trust unresolved or denied) — FR-004a fail-closed";
    return null;
  };
  // <repo>/.cct.toml and <repo>/.cct.local.toml (#460). One left in the old
  // directory is an error where it would have been read (#594), never a
  // setting dropped in silence.
  const projectLayer = (name: string, kind: ProjectFileKind): void => {
    const state = projectFileStates(opts.projectDir).find((s) => s.kind === kind)!;
    if (state.source !== "legacy") {
      fileLayer(name, newProjectPath(opts.projectDir, kind), projectGate);
      return;
    }
    const reason = projectGate();
    if (reason !== null) result.ignoredFiles.push({ file: state.path, reason });
    else result.errors.push(oldPlaceNote(state.path));
  };
  projectLayer("project", "config");
  projectLayer("project-local", "local");

  // Env layer: CCT_CONFIG__a__b=value → a.b = value
  const envTable: TomlTable = {};
  let envAny = false;
  for (const key of Object.keys(env).sort()) {
    if (!key.startsWith(ENV_CONFIG_CARRIER_PREFIX)) continue;
    const dotted = key.slice(ENV_CONFIG_CARRIER_PREFIX.length).split("__").join(".").toLowerCase();
    setPath(envTable, dotted, coerceScalar(env[key] as string));
    envAny = true;
  }
  if (envAny) layers.push({ name: "env", source: "<env:CCT_CONFIG__*>", table: envTable });

  // CLI layer: pi-code --set a.b=v (newline-joined in CCT_CLI_SETS or opts).
  const sets =
    opts.cliSets ??
    (env[ENV_CLI_SETS_NAME] ? (env[ENV_CLI_SETS_NAME] as string).split("\n") : []);
  const cliTable: TomlTable = {};
  let cliAny = false;
  for (const entry of sets) {
    const eq = entry.indexOf("=");
    if (eq <= 0) {
      result.warnings.push(`ignoring malformed --set entry: '${entry}'`);
      continue;
    }
    setPath(cliTable, entry.slice(0, eq).trim(), coerceScalar(entry.slice(eq + 1).trim()));
    cliAny = true;
  }
  if (cliAny) layers.push({ name: "cli", source: "<cli:--set>", table: cliTable });

  // Merge with provenance; protected keys route through the floor engine.
  for (const layer of layers) {
    for (const [dotted, value] of leaves(layer.table)) {
      const prior = result.resolved.get(dotted);
      const floor = isFloorPath(dotted);
      let kept: TomlValue = value;

      if (floor) {
        const { kept: k, decision } = applyFloorValue(
          dotted,
          layer.name,
          prior?.value,
          value,
        );
        kept = k as TomlValue;
        if (decision.action !== "unchanged") result.floorDecisions.push(decision);
        if (decision.action === "blocked-weakening") {
          result.warnings.push(
            `security floor: '${dotted}' from ${layer.source} would weaken protected policy — kept ${JSON.stringify(decision.kept)} (record: blocked-weakening)`,
          );
          continue; // provenance stays with the stronger prior
        }
      }

      const history = prior
        ? [...prior.history, { layer: prior.layer, source: prior.source, value: prior.value }]
        : [];
      result.resolved.set(dotted, {
        path: dotted,
        value: kept,
        layer: layer.name,
        source: layer.source,
        history,
        sensitive: isSensitivePath(dotted),
        floor,
      });
    }
  }

  for (const [dotted, entry] of result.resolved) setPath(result.config, dotted, entry.value);
  return result;
}

/** Explain one resolved key (FR-004 "explain why each final value was selected"). */
export function explainKey(result: LoadResult, dotted: string): string {
  const entry = result.resolved.get(dotted);
  if (!entry) {
    const near = [...result.resolved.keys()].filter((k) => k.includes(dotted)).slice(0, 8);
    return `key '${dotted}' is not set.${near.length ? ` Did you mean: ${near.join(", ")}` : ""}`;
  }
  const value = entry.sensitive ? "<redacted>" : JSON.stringify(entry.value);
  const lines = [
    `${dotted} = ${value}`,
    `  set by:  ${entry.layer} (${entry.source})`,
    entry.floor ? "  protected: security-floor key (monotonic)" : "",
    entry.sensitive ? "  sensitivity: redacted in exports and telemetry" : "",
  ];
  for (const h of [...entry.history].reverse()) {
    lines.push(
      `  overrode: ${entry.sensitive ? "<redacted>" : JSON.stringify(h.value)} from ${h.layer} (${h.source})`,
    );
  }
  return lines.filter(Boolean).join("\n");
}

/** Redacted resolved dump for /cct:config and pi-code export (NFR-003). */
export function redactedConfig(result: LoadResult): { [k: string]: unknown } {
  const out: { [k: string]: unknown } = {};
  for (const [dotted, entry] of [...result.resolved].sort(([a], [b]) => a.localeCompare(b))) {
    out[dotted] = entry.sensitive ? "<redacted>" : entry.value;
  }
  return out;
}
