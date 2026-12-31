// worktree-git.test.mjs — T7.3 thin git-exec + orchestration against a REAL
// throwaway git repo (FR-013). Run via tests/test-pi-runtime.sh. git is
// available in CI, so the isolation/cleanup/reconcile safety is genuinely
// verified, not mocked.

import { test } from "node:test";
import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import fs from "node:fs";
import os from "node:os";
import path from "node:path";

import {
  cleanupWorker,
  createWorker,
  discardWorker,
  emptyLedger,
  isWorktreeClean,
  listWorktrees,
  reconcile,
  setMergeStatus,
} from "../../adapters/pi/runtime/agents/worktree.ts";

const HAS_GIT = spawnSync("git", ["--version"], { encoding: "utf8" }).status === 0;
const NOW = "2026-07-31T00:00:00Z";

function initRepoAt(dir) {
  fs.mkdirSync(dir, { recursive: true });
  const g = (args) => spawnSync("git", ["-C", dir, ...args], { encoding: "utf8" });
  g(["init", "-q", "-b", "master"]);
  g(["config", "user.email", "t@example.com"]);
  g(["config", "user.name", "T"]);
  fs.writeFileSync(path.join(dir, "README.md"), "seed\n");
  g(["add", "-A"]);
  g(["commit", "-q", "-m", "seed"]);
  return dir;
}

function initRepo() {
  return initRepoAt(fs.mkdtempSync(path.join(os.tmpdir(), "cct-wt-repo-")));
}

const wtPath = (repo, name) => path.join(path.dirname(repo), path.basename(repo) + "-" + name);

test("createWorker makes a real isolated worktree on a new branch", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  const p = wtPath(repo, "w1");
  const res = createWorker(repo, emptyLedger(), {
    workerId: "w1", branch: "feature/w1", worktreePath: p, ownedAreas: ["src/a"],
  }, NOW);
  assert.equal(res.ok, true, res.reason || (res.errors || []).join("; "));
  assert.ok(fs.existsSync(p), "worktree dir exists");
  const live = listWorktrees(repo);
  // record.worktreePath is realpath-normalized to match git's output.
  const mine = live.find((l) => l.path === res.record.worktreePath);
  assert.ok(mine, "worktree appears in git worktree list");
  assert.equal(mine.branch, "feature/w1");
  assert.equal(mine.isPrimary, false);
  assert.equal(res.record.origin, "cct");
});

test("createWorker refuses a protected branch and never calls git", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  const before = listWorktrees(repo).length;
  const res = createWorker(repo, emptyLedger(), {
    workerId: "wm", branch: "master", worktreePath: wtPath(repo, "wm"),
  }, NOW);
  assert.equal(res.ok, false);
  assert.ok(res.errors.some((e) => /protected branch/.test(e)));
  assert.equal(listWorktrees(repo).length, before, "no worktree created");
});

test("cleanupWorker refuses unmerged work, then succeeds once merged", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  const p = wtPath(repo, "w2");
  let { ledger } = createWorker(repo, emptyLedger(), {
    workerId: "w2", branch: "feature/w2", worktreePath: p,
  }, NOW);

  const refused = cleanupWorker(repo, ledger, "w2");
  assert.equal(refused.ok, false);
  assert.ok(/unmerged/.test(refused.reason));
  assert.ok(fs.existsSync(p), "worktree not removed while unmerged");

  ledger = setMergeStatus(ledger, "w2", "merged");
  const ok = cleanupWorker(repo, ledger, "w2");
  assert.equal(ok.ok, true, ok.reason);
  assert.ok(!fs.existsSync(p), "worktree removed after merge");
  assert.equal(ok.ledger.workers.find((w) => w.workerId === "w2").cleanupStatus, "cleaned");
});

test("cleanupWorker refuses a dirty worktree unless forced", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  const p = wtPath(repo, "w3");
  let { ledger } = createWorker(repo, emptyLedger(), {
    workerId: "w3", branch: "feature/w3", worktreePath: p,
  }, NOW);
  ledger = setMergeStatus(ledger, "w3", "merged");
  fs.writeFileSync(path.join(p, "dirty.txt"), "uncommitted\n");
  assert.equal(isWorktreeClean(p), false);

  const refused = cleanupWorker(repo, ledger, "w3");
  assert.equal(refused.ok, false);
  assert.ok(/dirty/.test(refused.reason));
  assert.ok(fs.existsSync(p), "dirty worktree preserved");

  const forced = cleanupWorker(repo, ledger, "w3", { force: true });
  assert.equal(forced.ok, true, forced.reason);
  assert.ok(!fs.existsSync(p));
});

test("an untracked .cct/ file does not make a worktree dirty", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  const p = wtPath(repo, "w4");
  createWorker(repo, emptyLedger(), { workerId: "w4", branch: "feature/w4", worktreePath: p }, NOW);
  fs.mkdirSync(path.join(p, ".cct"), { recursive: true });
  fs.writeFileSync(path.join(p, ".cct", "scratch.json"), "{}\n");
  assert.equal(isWorktreeClean(p), true, ".cct/ untracked is ignored by the clean check");
});

test("cleanupWorker refuses an unknown / foreign worker id", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  const res = cleanupWorker(repo, emptyLedger(), "nobody");
  assert.equal(res.ok, false);
  assert.ok(/no such worker/.test(res.reason));
});

test("reconcile marks a vanished worktree stale (real git list)", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  const p = wtPath(repo, "w5");
  const { ledger } = createWorker(repo, emptyLedger(), {
    workerId: "w5", branch: "feature/w5", worktreePath: p,
  }, NOW);
  // Remove the worktree dir out-of-band (as if a user rm-rf'd it).
  fs.rmSync(p, { recursive: true, force: true });
  // "Live" = non-primary worktrees whose dir still exists (git may still list
  // a removed-but-unpruned worktree; existence is the real signal).
  const livePaths = listWorktrees(repo)
    .filter((l) => !l.isPrimary && fs.existsSync(l.path))
    .map((l) => l.path);
  const { ledger: next, stale } = reconcile(ledger, livePaths);
  assert.deepEqual(stale, ["w5"]);
  assert.equal(next.workers.find((w) => w.workerId === "w5").cleanupStatus, "stale");
});

test("reconcile reports a foreign worktree it did not create (never touches it)", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  const foreign = wtPath(repo, "foreign");
  // A worktree created directly, outside the manager/ledger.
  spawnSync("git", ["-C", repo, "worktree", "add", "-q", foreign, "-b", "feature/foreign"], { encoding: "utf8" });
  const livePaths = listWorktrees(repo)
    .filter((l) => !l.isPrimary && fs.existsSync(l.path))
    .map((l) => l.path);
  const { foreign: reported } = reconcile(emptyLedger(), livePaths);
  // git reports realpath'd paths (macOS /var -> /private/var).
  assert.ok(reported.includes(fs.realpathSync(foreign)), "foreign worktree reported");
  assert.ok(fs.existsSync(foreign), "foreign worktree left intact");
});

test("a foreign worktree RECORDED in the ledger is never removed, even forced", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  const foreign = wtPath(repo, "intruder");
  spawnSync("git", ["-C", repo, "worktree", "add", "-q", foreign, "-b", "feature/intruder"], { encoding: "utf8" });
  // A tampered/injected ledger entry pointing at a real foreign worktree.
  const ledger = {
    version: 1,
    workers: [{
      workerId: "intruder", branch: "feature/intruder", worktreePath: fs.realpathSync(foreign),
      featureId: null, tasks: [], ownedAreas: [], verificationStatus: "pending",
      mergeStatus: "merged", cleanupStatus: "active", createdAt: NOW, origin: "foreign",
    }],
  };
  const res = cleanupWorker(repo, ledger, "intruder", { force: true });
  assert.equal(res.ok, false);
  assert.ok(/foreign/.test(res.reason));
  assert.ok(fs.existsSync(foreign), "foreign worktree left intact even with force");
});

test("createWorker refuses a worktree path outside the managed root", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  const outside = path.join(path.parse(repo).root, "cct-outside-" + path.basename(repo));
  const res = createWorker(repo, emptyLedger(), {
    workerId: "wout", branch: "feature/wout", worktreePath: outside,
  }, NOW);
  assert.equal(res.ok, false);
  assert.ok((res.errors || []).some((e) => /managed root/.test(e)));
  assert.ok(!fs.existsSync(outside), "nothing created outside the managed root");
});

test("createWorker refuses a symlink escape out of the managed root", { skip: !HAS_GIT }, () => {
  // Managed root = the repo's parent. Put a symlink INSIDE it pointing OUTSIDE,
  // then request a worktree under the symlink. Lexically it looks contained;
  // by realpath it escapes and must be refused.
  const managedRoot = fs.mkdtempSync(path.join(os.tmpdir(), "cct-mroot-"));
  const repo = initRepoAt(path.join(managedRoot, "repo"));
  const outside = fs.mkdtempSync(path.join(os.tmpdir(), "cct-escape-")); // sibling of managedRoot
  fs.symlinkSync(outside, path.join(managedRoot, "link-out"));
  const escapePath = path.join(managedRoot, "link-out", "worker"); // -> <outside>/worker

  const res = createWorker(repo, emptyLedger(), {
    workerId: "wesc", branch: "feature/wesc", worktreePath: escapePath,
  }, NOW);
  assert.equal(res.ok, false);
  assert.ok((res.errors || []).some((e) => /managed root|symlink escape/.test(e)), (res.errors || []).join("; "));
  assert.ok(!fs.existsSync(path.join(outside, "worker")), "no worktree created outside via the symlink");
});

const branchExists = (repo, b) =>
  spawnSync("git", ["-C", repo, "show-ref", "--verify", "--quiet", `refs/heads/${b}`]).status === 0;
const headOf = (dir) =>
  spawnSync("git", ["-C", dir, "rev-parse", "HEAD"], { encoding: "utf8" }).stdout.trim();

test("createWorker checks the materialized worktree before recording it", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  const p = wtPath(repo, "c1");
  const req = { workerId: "c1", branch: "feature/c1", worktreePath: p };
  let sawFile = false;
  const res = createWorker(repo, emptyLedger(), req, NOW, { check: (dir) => {
    sawFile = fs.existsSync(path.join(dir, "README.md"));
    return ["bad config"];
  } });
  assert.equal(sawFile, true);
  assert.equal(res.ok, false);
  assert.equal(res.refused, true);
  assert.deepEqual(res.errors, ["bad config"]);
  assert.equal(res.reason, undefined);
  assert.equal(res.ledger.workers.length, 0);
  assert.equal(fs.existsSync(p), false);
  assert.equal(branchExists(repo, "feature/c1"), false);
  assert.equal(listWorktrees(repo).length, 1);
  assert.equal(createWorker(repo, emptyLedger(), req, NOW, { check: () => [] }).ok, true);
});

test("createWorker rolls back when the check itself throws", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  const p = wtPath(repo, "c2");
  const res = createWorker(repo, emptyLedger(), { workerId: "c2", branch: "feature/c2", worktreePath: p }, NOW, { check: () => {
    throw new Error("boom");
  } });
  assert.equal(res.refused, true);
  assert.match(res.errors[0], /could not be checked: boom/);
  assert.equal(fs.existsSync(p), false);
  assert.equal(branchExists(repo, "feature/c2"), false);
});

test("a failed create keeps a branch that was already there", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  spawnSync("git", ["-C", repo, "branch", "feature/c3"]);
  const res = createWorker(repo, emptyLedger(), { workerId: "c3", branch: "feature/c3", worktreePath: wtPath(repo, "c3") }, NOW, { check: () => ["x"] });
  assert.equal(res.ok, false);
  assert.equal(res.refused, undefined);
  assert.equal(branchExists(repo, "feature/c3"), true);
});

const hook = (repo, body) => {
  const f = path.join(repo, ".git", "hooks", "post-checkout");
  fs.mkdirSync(path.dirname(f), { recursive: true });
  fs.writeFileSync(f, `#!/bin/sh\n${body}\n`, { mode: 0o755 });
};
const refuse = { check: () => ["bad config"] };
const make = (repo, id, opts) => {
  const p = wtPath(repo, id);
  return { p, branch: `feature/${id}`, res: createWorker(repo, emptyLedger(), { workerId: id, branch: `feature/${id}`, worktreePath: p }, NOW, opts) };
};
const isRegistered = (repo, id) => listWorktrees(repo).some((l) => l.branch === `feature/${id}`);

for (const [what, body, file] of [
  ["an untracked file", "echo keep > hook-output.txt", "hook-output.txt"],
  ["an ignored file", "echo secret.env > \"$(git rev-parse --git-common-dir)/info/exclude\"; echo keep > secret.env", "secret.env"],
  ["a tracked file", "echo keep >> README.md", "README.md"],
]) {
  test(`a refused worker keeps its worktree when a checkout hook wrote ${what}`, { skip: !HAS_GIT }, () => {
    const repo = initRepo();
    hook(repo, body);
    const { p, branch, res } = make(repo, "h1", refuse);
    assert.equal(res.refused, true);
    assert.match(res.reason, new RegExp(`changed '${file}'`));
    assert.ok(res.reason.includes(p) && res.reason.includes(branch));
    assert.match(fs.readFileSync(path.join(p, file), "utf8"), /keep/);
    assert.ok(branchExists(repo, branch) && isRegistered(repo, "h1"));
    assert.equal(res.ledger.workers.length, 0);
  });
}

test("a refused worker keeps its worktree when a checkout hook changed a file's mode", { skip: !HAS_GIT || process.platform === "win32" }, () => {
  const repo = initRepo();
  hook(repo, "chmod +x README.md");
  const { p, res } = make(repo, "h2", refuse);
  assert.match(res.reason, /changed 'README.md'/);
  assert.ok(fs.existsSync(p));
});

test("a failing checkout hook leaves nothing when it wrote nothing, and says so", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  hook(repo, "exit 1");
  const { p, branch, res } = make(repo, "h3");
  assert.equal(res.ok, false);
  assert.match(res.reason, /post-checkout hook/);
  assert.match(res.reason, /was removed/);
  assert.doesNotMatch(res.reason, /Preparing worktree/);
  assert.equal(fs.existsSync(p), false);
  assert.equal(branchExists(repo, branch), false);
  assert.equal(listWorktrees(repo).length, 1);
});

test("a failing checkout hook that wrote a file keeps the worktree and the branch", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  hook(repo, "echo keep > hook-output.txt; exit 1");
  const { p, branch, res } = make(repo, "h4");
  assert.equal(res.ok, false);
  assert.ok(res.reason.includes(p) && res.reason.includes(branch));
  assert.ok(fs.existsSync(path.join(p, "hook-output.txt")));
  assert.ok(branchExists(repo, branch) && isRegistered(repo, "h4"));
});

test("a failed create leaves another worktree at the same path alone", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  const p = wtPath(repo, "h5");
  spawnSync("git", ["-C", repo, "worktree", "add", "-q", p, "-b", "someone/else"]);
  const { branch, res } = make(repo, "h5");
  assert.equal(res.ok, false);
  assert.ok(fs.existsSync(p) && branchExists(repo, "someone/else"));
  assert.equal(branchExists(repo, branch), false);
});

test("discardWorker undoes only an untouched worker of the same launch", { skip: !HAS_GIT }, () => {
  const repo = initRepo();
  const { p, branch, res: made } = make(repo, "d1", { launchId: "launch-1" });
  const { ledger } = made;
  const base = headOf(repo);
  const kept = (l, id = "launch-1") => {
    const r = discardWorker(repo, l, "d1", id);
    assert.equal(r.ok, false);
    assert.equal(r.ledger, l);
    assert.ok(fs.existsSync(p) && branchExists(repo, branch));
    return r.reason;
  };
  const withRecord = (change) => ({ ...ledger, workers: ledger.workers.map((w) => ({ ...w, ...change })) });
  assert.equal(discardWorker(repo, ledger, "nobody", "launch-1").ok, false);
  assert.match(kept(ledger, "launch-2"), /not made by this launch/);
  assert.match(kept(ledger, ""), /not made by this launch/);
  assert.match(kept(withRecord({ launchId: null }), ""), /not made by this launch/);
  assert.match(kept(withRecord({ origin: "foreign" })), /non-CCT \(foreign\)/);
  assert.match(kept(withRecord({ worktreePath: fs.realpathSync(repo) })), /primary/);
  assert.match(kept(withRecord({ branch: "someone/else" })), /another branch/);
  fs.writeFileSync(path.join(p, "work.txt"), "x");
  assert.match(kept(ledger), /changed 'work.txt'/);
  spawnSync("git", ["-C", p, "add", "-A"]);
  assert.match(kept(ledger), /changed 'work.txt'/);
  spawnSync("git", ["-C", p, "commit", "-q", "-m", "work"]);
  assert.match(kept(ledger), /HEAD has moved/);
  spawnSync("git", ["-C", p, "reset", "-q", "--hard", base]);
  const res = discardWorker(repo, ledger, "d1", "launch-1");
  assert.equal(res.ok, true, res.reason);
  assert.equal(res.ledger.workers.length, 0);
  assert.equal(fs.existsSync(p), false);
  assert.equal(branchExists(repo, branch), false);
});
