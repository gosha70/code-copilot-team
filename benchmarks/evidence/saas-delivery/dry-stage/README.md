# Dry stage record (task 6 of the arms, SaaS delivery benchmark)

Made on 2026-12-27 on the Mac that will run the paid stages. **No model was
called and no key was given.** Claude Code and the reviewer were the scripted
stand-ins of `benchmarks/adapters/saas_delivery/dry/`; the machines, CCT, its
installation, its auto-build driver, the arm records and the grading were the
real ones. It shows that the arms work and says nothing about any agent.

The starting project was the real one (`7578e890e346fad139e34ce8900fd6b72ef7ccb1`).
The task was a trivial one made for this check, none of T1 to T10. Its test
command is the one of the project's own CI: the database, the migrations and
the backend's tests.

| Question | Answer |
|---|---|
| Is the arm record of `plain` and `plain-recheck` clean? | Yes: no file was loaded. The project's own `.claude/skills` were in the workspace and are not counted |
| Is that of `cct`? | Yes: 205 files, each agent, command and hook with the hash of the pinned commit's; the reviewer answered before the start |
| Does the driver run unattended on this repository, unchanged? | Yes: a plan session, two phases, one review that failed, its fix, a second round that passed, `landed` (`driver-events.jsonl`) |
| Are both trees saved? | Yes, and graded in fresh machines (`acceptance.json`) |
| Do the project's tests run on them? | Yes, in the attempt's machine, each tree as on a fresh checkout, after the containers and data of the arm are gone (`visible-tests.json`) |
| Is a paid stage refused here? | Yes, by the tests: without a pushed manifest, with the stand-in, without the keys, on another machine image |

`report.md` is the printed report. The trees and transcripts are not committed.

Also tried in one real machine: `claude --version` prints 2.1.358 and writes
nothing into the configuration directory; a session stopped at its time limit
leaves no process running; a file that only root may read is in the saved tree;
clearing Docker removes a running container and its volume and keeps the images.

**What a saved tree leaves out**: `.git`, `.cct`, installed dependencies
(`node_modules`, `.venv`), caches, and what test runs write (`.coverage`,
`htmlcov`, the browser tests' reports). The list is in the manifest. Everything
else stays, ignored by Git or not, and links stay links.

## Found on the way

- **The driver needs `.cct/` to be ignored by the project.** Otherwise it
  commits its own ledger with the first phase and then stops, because the
  ledger changes again before the review. CCT's own repository ignores the
  directory, this project does not. The arm adds it to `.git/info/exclude`.
- **A resumed session reports its whole total again**, cost and tokens (Claude
  Code 2.1.277 and later). The driver adds that total to what it had counted,
  so its ledger overstates a phase whose session was continued. The benchmark
  counts from the sessions' own results. **The driver's cost cap acts on the
  inflated total**, so it would stop `cct` before its ceiling is spent. This has
  to change in CCT before a paid stage: `freeze` runs the driver of the
  manifest's commit with sessions that are resumed and refuses a paid stage
  with `cct` while it counts them twice, as it does today.
- **The driver's `fix_sessions` does not count sessions that answer a review.**
  The report adds them.

## Limits

- The real Claude Code never ran. Its options and message shapes are taken from
  its documentation, not from a run.
- The stand-ins finish in seconds: nothing here says how long an attempt takes.
