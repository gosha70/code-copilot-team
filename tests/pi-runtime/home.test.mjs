// home.test.mjs — the CCT home resolver in the Pi runtime (#411).
// Run via tests/test-pi-runtime.sh (node --experimental-strip-types --test).

import { test } from "node:test";
import assert from "node:assert/strict";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import {
  ENV_HOME,
  HOME_DEFAULT_REL,
  HOME_LEGACY_REL,
  cctHome,
  cctHomePath,
  legacyHits,
  unmigrated,
  unmigratedNote,
} from "../../adapters/pi/runtime/config/home.ts";
import { loadLayeredConfig } from "../../adapters/pi/runtime/config/loader.ts";
import { audit, auditLogPath } from "../../adapters/pi/runtime/policy/audit.ts";

function withHome(fn) {
  const tmp = fs.mkdtempSync(path.join(os.tmpdir(), "cct-home-"));
  const saved = { HOME: process.env.HOME, [ENV_HOME]: process.env[ENV_HOME] };
  process.env.HOME = tmp;
  delete process.env[ENV_HOME];
  try {
    fn(tmp);
  } finally {
    process.env.HOME = saved.HOME;
    if (saved[ENV_HOME] === undefined) delete process.env[ENV_HOME];
    else process.env[ENV_HOME] = saved[ENV_HOME];
    fs.rmSync(tmp, { recursive: true, force: true });
  }
}

test("the default home is ~/.cct and a missing entry is created under it", () => {
  withHome((tmp) => {
    assert.equal(cctHome(), path.join(tmp, HOME_DEFAULT_REL));
    assert.equal(cctHomePath("config.toml"), path.join(tmp, HOME_DEFAULT_REL, "config.toml"));
  });
});

test("an entry only in the old home is unmigrated, and its path is still the home's (#594)", () => {
  withHome((tmp) => {
    const old = path.join(tmp, HOME_LEGACY_REL, "config.toml");
    fs.mkdirSync(path.dirname(old), { recursive: true });
    fs.writeFileSync(old, "");
    const file = cctHomePath("config.toml");
    assert.equal(file, path.join(tmp, HOME_DEFAULT_REL, "config.toml"));
    assert.equal(unmigrated(file), old);
    assert.equal(
      unmigratedNote(file),
      `config.toml is still in the old home, at ${old}, which CCT no longer reads. Move it with: cct home migrate`,
    );
    assert.equal(unmigrated(cctHomePath("llms.toml")), null);
    assert.equal(unmigratedNote(cctHomePath("llms.toml")), null);
    assert.equal(unmigrated(path.join(tmp, "elsewhere", "config.toml")), null);
  });
});

test("the audit log is not begun beside an old pi/, and follows it once moved", () => {
  withHome((tmp) => {
    const record = { mode: "print", actor: "t", decision: "deny", rule: null, subject: "s", origin: "permissions" };
    const oldPi = path.join(tmp, HOME_LEGACY_REL, "pi");
    fs.mkdirSync(oldPi, { recursive: true });
    fs.writeFileSync(path.join(oldPi, "audit.log"), "old\n");
    assert.equal(unmigrated(auditLogPath()), oldPi);
    audit(record);
    assert.equal(fs.existsSync(path.join(tmp, HOME_DEFAULT_REL)), false);
    assert.equal(fs.readFileSync(path.join(oldPi, "audit.log"), "utf8"), "old\n");
    fs.renameSync(path.join(tmp, HOME_LEGACY_REL), path.join(tmp, HOME_DEFAULT_REL));
    audit(record);
    assert.match(fs.readFileSync(auditLogPath(), "utf8"), /^old\n\{.*"decision":"deny"/);
  });
});

test("an unmigrated global config is a configuration error, never defaults in silence", () => {
  withHome((tmp) => {
    const old = path.join(tmp, HOME_LEGACY_REL, "config.toml");
    fs.mkdirSync(path.dirname(old), { recursive: true });
    fs.writeFileSync(old, "[security]\ndeny_network = true\n");
    const load = () =>
      loadLayeredConfig({
        globalDir: path.dirname(cctHomePath("config.toml")),
        projectDir: tmp,
        trusted: false,
        profile: "disciplined",
        env: {},
      });
    assert.match(load().errors.join("\n"), /config\.toml is still in the old home.*cct home migrate/);
    fs.renameSync(path.join(tmp, HOME_LEGACY_REL), path.join(tmp, HOME_DEFAULT_REL));
    const moved = load();
    assert.deepEqual(moved.errors, []);
    assert.equal(moved.resolved.get("security.deny_network").value, true);
  });
});

test("a dangling home entry still selects the home, never the stale legacy copy", () => {
  withHome((tmp) => {
    fs.mkdirSync(path.join(tmp, HOME_DEFAULT_REL), { recursive: true });
    fs.mkdirSync(path.join(tmp, HOME_LEGACY_REL), { recursive: true });
    fs.writeFileSync(path.join(tmp, HOME_LEGACY_REL, "providers.toml"), "stale");
    fs.symlinkSync(path.join(tmp, "nowhere"), path.join(tmp, HOME_DEFAULT_REL, "providers.toml"));
    assert.equal(unmigrated(cctHomePath("providers.toml")), null);
    assert.deepEqual(legacyHits(), []);
  });
});

test("the home wins when both have the entry", () => {
  withHome((tmp) => {
    for (const d of [HOME_DEFAULT_REL, HOME_LEGACY_REL]) {
      fs.mkdirSync(path.join(tmp, d), { recursive: true });
      fs.writeFileSync(path.join(tmp, d, "config.toml"), "");
    }
    assert.equal(unmigrated(cctHomePath("config.toml")), null);
  });
});

test("CCT_HOME overrides everything with no fallback", () => {
  withHome((tmp) => {
    fs.mkdirSync(path.join(tmp, HOME_LEGACY_REL), { recursive: true });
    fs.writeFileSync(path.join(tmp, HOME_LEGACY_REL, "config.toml"), "");
    process.env[ENV_HOME] = "/srv/cct";
    assert.equal(cctHome(), "/srv/cct");
    assert.equal(cctHomePath("config.toml"), path.join("/srv/cct", "config.toml"));
    assert.equal(unmigrated(cctHomePath("config.toml")), null);
    assert.deepEqual(legacyHits(), []);
  });
});

test("legacyHits lists what is only in the legacy home", () => {
  withHome((tmp) => {
    assert.deepEqual(legacyHits(), []);
    fs.mkdirSync(path.join(tmp, HOME_LEGACY_REL, "pi"), { recursive: true });
    fs.writeFileSync(path.join(tmp, HOME_LEGACY_REL, "providers.toml"), "");
    fs.mkdirSync(path.join(tmp, HOME_DEFAULT_REL), { recursive: true });
    fs.writeFileSync(path.join(tmp, HOME_DEFAULT_REL, "providers.toml"), "");
    assert.deepEqual(legacyHits(), ["pi"]);
  });
});
