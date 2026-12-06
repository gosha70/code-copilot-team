# S8 rulings — the review of #577 at f523b9d

The owner's rulings of 2026-12-05 on the review of #577 (S8, Kiro) at
`f523b9d`, which found nothing blocking and five nits.

What the choices rested on, read from the code:

- **The guard's tool names.** The probe's temporary agent trusts Kiro's
  shell tool as both `execute_bash` and `shell`, while the guard's hook and
  its count of calls accepted `shell` alone, the name kiro-cli 3.8.1 gives
  (`verification/kiro-capture.md`, section 5).
- **A guard that does not watch.** The agent pre-approves the shell tool,
  so a Kiro that ran no hook would run whatever its model asked for; the
  probe noticed only when the canary's command ran with no call in the
  hook's log.
- **The scan.** While any Kiro launch stamp was unmatched, every resume and
  `cct llm sessions --harness kiro` parsed every session file Kiro keeps.
- **The session a test leaves.** Kiro has no option that saves no session,
  so each test's session stayed in the user's Kiro history.
- **Nit 3,** a v3 session whose model is changed inside Kiro before it is
  matched staying unmatched, the owner left as it is: it never
  misattributes a session, and FR-17's S8 note says so.

## The rulings

1. **Both tool names.** The guard's hook and its count take the shell tool
   under either name the agent trusts.
2. **A test the guard did not watch decides nothing,** as Pi's does (#569),
   by a marker of the guard's loading. The owner approved a short run of the
   real Kiro under their login to find one.
3. **The scan is narrowed by date,** as Codex's is by its day folders.
4. **A test deletes the session Kiro saved for it,** with `kiro-cli chat
   --delete-session`, which the owner approved a real run to confirm.

## What the real Kiro showed, and what was built

`verification/kiro-review-capture.md` (kiro-cli 3.8.1, one prompt): an
`agentSpawn` hook is a hook key Kiro accepts (`kiro-cli agent validate`),
but it does not run in a headless run, so it cannot mark the guard's
loading. Kiro prints `[tool] Running: <command>` on stderr for each command
it runs, and only `[tool] status: Failed` for one a hook blocks
(`kiro-capture.md`, section 5): ruling 2 is built on that instead. A test
in which Kiro ran more commands than the guard let through decides
nothing. One in which no command ran is decided as before: nothing ran
unguarded. `chat --delete-session <id>`, with stdin closed, exits 0 and
removes the session's files; `chat --list-sessions` also lists the
account's cloud sessions from any directory, so only the session listed
for the test's scratch directory, whose own file names that directory, is
deleted. `verification/kiro-probe-capture.md`, run again: the test passes,
the unknown model fails, and no session is left.
