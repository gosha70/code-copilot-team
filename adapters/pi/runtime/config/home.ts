/**
 * The one place in the Pi runtime that knows where CCT keeps a user's files
 * (#411).
 *
 * The home is `${CCT_HOME:-~/.cct}`, and nothing else is read or written. An
 * entry left in the old home `~/.code-copilot-team` and absent from the home
 * is UNMIGRATED (#594): it is reported, and nothing creates it in the home,
 * which would shadow the old one. Nothing here moves a file: `cct home
 * migrate` is the only mover.
 *
 * Mirrors scripts/lib/cct-home.sh (bash) and
 * scripts/session_analytics/home.py (Python) rule for rule.
 */

import * as fs from "node:fs";
import * as os from "node:os";
import * as path from "node:path";

export const ENV_HOME = "CCT_HOME";
export const HOME_DEFAULT_REL = ".cct";
/** No longer read: named in messages, and moved by `cct home migrate`. */
export const HOME_LEGACY_REL = ".code-copilot-team";
/** An entry `cct home migrate` set aside; reported there, never listed here. */
export const MIGRATE_ASIDE_PREFIX = ".cct-migrate-aside.";

/** The home directory; it may not exist yet. */
export function cctHome(env: NodeJS.ProcessEnv = process.env): string {
  const override = env[ENV_HOME];
  return override && override.length > 0 ? override : path.join(os.homedir(), HOME_DEFAULT_REL);
}

/** True if the entry exists, a dangling symlink included (no final-link follow). */
function present(p: string): boolean {
  try {
    fs.lstatSync(p);
    return true;
  } catch {
    return false;
  }
}

export function legacyHome(): string {
  return path.join(os.homedir(), HOME_LEGACY_REL);
}

/** The path to read, write or create `relative` at. */
export function cctHomePath(relative: string, env: NodeJS.ProcessEnv = process.env): string {
  return path.join(cctHome(env), relative);
}

/**
 * The old path of the entry `file` belongs to, while that entry is
 * unmigrated; else null. The TOP-LEVEL entry decides: `pi/audit.log` is
 * unmigrated while `pi/` is only in the old home. A path outside the home is
 * never unmigrated.
 */
export function unmigrated(file: string, env: NodeJS.ProcessEnv = process.env): string | null {
  if (env[ENV_HOME] && env[ENV_HOME]!.length > 0) return null;
  const home = cctHome(env);
  const entry = path.relative(home, file).split(path.sep)[0];
  if (!entry || entry === ".." || present(path.join(home, entry))) return null;
  const old = path.join(legacyHome(), entry);
  return present(old) ? old : null;
}

/** The one message for an unmigrated entry, else null. */
export function unmigratedNote(file: string, env: NodeJS.ProcessEnv = process.env): string | null {
  const old = unmigrated(file, env);
  if (old === null) return null;
  return `${path.basename(old)} is still in the old home, at ${old}, which CCT no longer reads. Move it with: cct home migrate`;
}

/** The unmigrated entries. */
export function legacyHits(env: NodeJS.ProcessEnv = process.env): string[] {
  if (env[ENV_HOME] && env[ENV_HOME]!.length > 0) return [];
  const legacy = legacyHome();
  if (!fs.existsSync(legacy) || !fs.statSync(legacy).isDirectory()) return [];
  const home = cctHome(env);
  return fs
    .readdirSync(legacy)
    .filter((name) => !name.startsWith(MIGRATE_ASIDE_PREFIX) && !present(path.join(home, name)))
    .sort();
}
