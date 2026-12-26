---
feature_id: driver-known-defects
spec_mode: full
risk_category: integration
justification: |
  Five small repairs, but two are in the checks an unattended run leans on:
  what the supervisor does after a driver stop under routing, and the scope
  check of a delegated packet. A mistake in either launches a session nobody
  asked for or accepts a change outside its scope. So full mode.
status: approved
date: 2026-12-26
issue: none
origin:
  transcripts:
    - specs/driver-known-defects/origin/2026-12-26-owner-instruction.md
  user_messages:
    - "2026-12-26: Yes fix them"
  origin_claim: |
    The orchestrator listed "Small known defects, with no issue filed" and
    asked "Should I fix these small defects as the next batch, with the same
    process and one PR for the driver and one for Session Analytics?". The
    owner answered "Yes fix them". The driver half of the list: "With routing
    on, the words "rate limit" in a session's text are taken for a real usage
    limit."; "The supervisor's check of which files changed misses some
    renames and file names that Git puts in quotes."; "When you accept the
    review of a hand-made fix, the saved record is a copy of an earlier
    pass."; and "Smaller: a fragile copy step in the harness probe, and one
    outdated line in the review instructions."
---

# Plan: five known defects of the auto-build driver, its supervisor, the harness probe and the review instructions

Approved under the owner's answer of 2026-12-26, verbatim: "Yes fix them",
given to the question whether to fix these defects "as the next batch, with
the same process". The same process is the owner's instruction of 2026-12-25,
verbatim: "It is merge continue working on the next issues. You are allowed
to init a group of agents - each group works on each issue: you can use Fable
for plan and final CR; otherwise - use Opus 5.6 with appropriate effort". The
owner reviews the pull request; nobody else merges. The pull request closes
no issue.

## Files

| File | Change | Requirement |
|---|---|---|
| `scripts/cooldown-supervisor.sh` | routed mode: what the classifier reads after the run's launch, the note in the park's text, the journal event; the stop record selected by one piece of code for both modes | FR-1 to FR-6 |
| `scripts/cooldown-supervisor.sh` | `rt_packet_evaluate`: one listing, paths as they are, no rename entries, a failed listing is a violation; the delegate round's refusal says whether the revert succeeded | FR-7 to FR-11 |
| `tests/test-cooldown-supervisor.sh` | routed scenarios for SC-1 to SC-10, in the "#629" section, where the stand-in driver and `kit_routed` are | SC-1 to SC-10 |
| `tests/test-routing-delegation.sh` | packet scenarios for SC-11 to SC-16, beside the scope tests of T4.2 | SC-11 to SC-16 |
| `scripts/auto-build-loop.sh` | the artifact-recovery arm of `resume_parked` only: the record of an accepted review, the source of a passed review's copy, the two journal details | FR-12 to FR-15 |
| `tests/test-auto-build-loop.sh` | scenarios for SC-17 and SC-18 | SC-17 to SC-19 |
| `scripts/harness-probe.sh` | `build_side` only: the export in two steps, the two stop reasons | FR-16 to FR-18 |
| `tests/test-harness-probe.sh` | tests for SC-20 to SC-23 | SC-20 to SC-23 |
| `shared/skills/review-loop/SKILL.md`, `shared/docs/code-reviewer-assistant-guide.md` | one line each | FR-19 |
| `adapters/claude-code/plugin/skills/review-loop/SKILL.md`, `adapters/cursor/.cursor/rules/review-loop.mdc`, `adapters/github-copilot/.github/instructions/review-loop.instructions.md`, `adapters/pi/resources/skills/review-loop/SKILL.md` | whatever `scripts/generate.sh` writes; never by hand | FR-19 |
| `tests/test-counts.env`, `docs/repo-structure.md` | the pinned counts of `test-routing-delegation.sh`, `test-auto-build-loop.sh` and `test-harness-probe.sh`, the same number in both; no other line | SC-25 |
| `docs/auto-build.md`, `docs/llm-routing.md`, `docs/harness-refinement.md` | the sentences FR-20 names | FR-20 |
| `CHANGELOG.md` | one new first entry under `[Unreleased]` "Fixed"; one sentence of the existing supervisor entry | FR-21 |

No other file changes. In particular: nothing under `scripts/lib/`, no
schema, nothing under `scripts/session_analytics/`, nothing under a
`.claude/` directory, and `tests/test-cooldown-supervisor.sh` has no pinned
count to move. If `scripts/generate.sh` rewrites a file that the table does
not name, the change in `shared/` was wider than one line each: look again.

## Design

Behaviour is in spec.md. What follows is where it goes and what must not
break.

### Part A: routed mode

`routing_iteration` launches the run's command, then calls `rr_result` with
the launch's output as the text to classify. The change puts one decision
between the two: which file the classifier is given (FR-1). Plain mode
already makes the same reading in `classify` and `classify_driver_park`: the
exit code, the stop record of the launch, the ledger's status. The selection
of the stop record moves into one function that both modes call (FR-3);
routed mode records the driver's highest escalation number before the launch,
as plain mode does.

"Nothing" is an empty file handed to `rr_result`. The classifier, the action
table and the apply step then do what they do for an output without a
provider word, so the attempt's `result` and `checkpoint` files, the retry
counters and the recovery at the next start need no special case (FR-4). The
only thing added to that path is the note: the decision's journal text is
replaced by FR-2's text before the result is written, which is the text
`rt_apply_result` passes on to the park. Prototyped: 2 launches become 1, the
profile is not disabled, the pool is not cooled, and a second start resumes.

`scripts/lib/routing-result.sh` is not edited. Its patterns and precedence
are pinned by four suites, and the defect is in what it is given.

The delegate and reconcile launches keep classifying the whole stream: their
child is a backend session and its output is the provider's.

### Part B: the packet scope check

`rt_packet_evaluate` reads `git diff --cached --name-only` for scope and
`git diff --cached --numstat` for the counts, each through `$(…)` with
errors discarded. The change reads one listing that carries both the counts
and the path, with paths as they are and renames off, into a file, checks the
git commands' exit statuses, and walks that file twice: scope for every path
first, then the counts (FR-7 to FR-10). In bash 3.2 a NUL-separated listing
is read with `read -r -d ''` from a file or a process substitution, never
through `$(…)`, which drops NUL bytes. The listing file lives in the packet's
runtime directory (`RT_DIR`), never inside the packet worktree, and is
removed on every return.

Order stays frozen: staging, scope for every path, counts, and only then (in
the callers) the verifiers.

The callers are `rt_delegate_round_result` and `reconcile_run`. Only the
first prints "diff reverted"; it now reads the exit status of the revert
commands it already runs (FR-11). The reconcile caller's message says the
canonical worktree was never touched, which stays true.

Prototyped: the three quoted names are accepted; both moves into scope are
refused naming the old path; the move on a failing round is refused as a
rewrite; the `index.lock` case is refused; a moved 10-line file counts 20.

### Part C: the recovery record

In the artifact-recovery arm, after `run_review_loop` returns:
`review_bypassed <the recovery review's ledger directory>` already tells a
person's approval from a PASS (the summary and the pull request text use it).
On a bypass the record is composed (FR-12); the phase record's bypass branch
in `archive_phase_review_artifact` is the model for the front matter and the
findings lines. Sharing code with it is the builder's choice; either way the
phase record's bytes do not change (FR-15). On a PASS the copy's source is
the directory the runner wrote to, the expression `review_since_last_review`
already uses for the landing record (FR-13).

### Part D: the probe

`build_side`: `git archive --format=tar -o <file> <commit>`, then `tar -x -f
<file> -C <tree>`, each with its status read and its stderr kept in the work
directory; `finish` on a failure (FR-17). The archive file sits beside the
tree in the side's work directory, not in it. `finish` already writes the
record, removes the work directory and exits.

### Part E

Two lines of prose and a run of `scripts/generate.sh`.

## Documentation

- `docs/auto-build.md`, "Under the Cooldown Supervisor", the second of the
  "Three things to know": with `--routing` a failed launch is read by the
  routing rules, which now get the driver's record of a session or provider
  failure and nothing for a stop that needs a person; such a stop parks with
  `routing_unknown_failure` and says what decided it. A launch that left no
  record and no parked ledger is still read from its output.
- `docs/llm-routing.md`, "Execution is bounded by construction": a moved file
  is a removal and an addition, both checked and both counted; a worktree
  whose changes cannot be listed is refused.
- `docs/harness-refinement.md`, step 2 of `run`: a failed export stops the
  run before anything is generated or evaluated, with a record that names the
  step.
- The docs site reads link syntax even inside code spans: describe a Markdown
  link in words.

## Test strategy

Tests first. For every criterion marked "fails on master" the builder runs
the new test against the unchanged script, sees it fail, and quotes the
failing lines in the final message.

- **Part A** uses what the "#629" section of the supervisor suite already
  has: the stand-in driver (`park`, `record`, `.step-<n>` files), `kit_routed`
  and the one-profile registry. Assertions read the supervisor's `run.json`,
  its `events.jsonl`, the notification file, the last printed line,
  `routing/result-1.json` and the routing state file.
- **Part B** uses `delegate_fixture`, `edit_script` and `sup_del` of T4.2. A
  packet's edit script must create `src/util` before writing into it (the
  packet worktree has no empty directories). A file outside the allowlist or
  under `tests/` has to be in the fixture's base commit before the packet
  moves it. The `index.lock` case writes the lock where `git rev-parse
  --git-dir` points inside the packet worktree; it needs no `chmod` and holds
  as root.
- **Part C** scenarios use only helpers defined before the suite's first
  scenario (`setup_project`, `single_phase`, `run_driver`,
  `fake_review_decide`, `FAIL_ALWAYS_PROFILE`), so that the suite's preamble
  plus the new section runs alone in under a minute (tasks.md gives the
  cut). The stop is made by a `project-test.sh` that passes until phase 1 is
  done and fails until `fixed.flag` exists.
- **Part D** stand-ins are shell scripts first on `PATH` for one run: a
  `tar`, and a `git` that passes every call but `archive` to the real `git`.
  None reads standard input (after the change `tar` has no pipe to read, and
  a stand-in that waits on it hangs the suite). The pipe model follows
  `tests/test-review-loop.sh`, "pipe-bin": the writer ignores SIGPIPE and
  exits 141 when a write is refused.
- `tests/test-harness-probe.sh` runs in the foreground only.

## What was tried

A prototype of Parts A to D, in copies outside every worktree, on macOS with
bash 3.2: every "fails on master" criterion of Parts A, B and D and SC-17 and
SC-18 was seen failing on master and passing on the prototype, except FR-11's
wording (SC-15's last clause), which the prototype did not build. Against the
prototype the existing suites pass with their pinned counts:
`test-cooldown-supervisor.sh` 134, `test-routing-config.sh` 379,
`test-routing-failover.sh` 260, `test-routing-delegation.sh` 186,
`test-routing-recovery.sh` 426, `test-harness-probe.sh` 317. The driver suite
was **not** run against the prototype of Part C; its change is confined to
one arm of `resume_parked`.

The prototype is not in this branch. It is evidence that the design fits in
the lines named, not code to copy.

## test.command

One command, run from the repository root. In order:

1. Alone, because they rewrite `adapters/`: `bash -n` of the three scripts,
   `tests/test-generate.sh`, and the staleness check (`scripts/generate.sh`
   must leave `adapters/` unchanged). If any fails the command stops here.
2. Two groups start in the background, each with its own throwaway `HOME`
   and its own log: `tests/test-auto-build-loop.sh`; and the supervisor suite
   followed by `test-routing-config.sh`, `test-routing-failover.sh`,
   `test-routing-delegation.sh` and `test-routing-recovery.sh`.
3. In the foreground meanwhile: `tests/test-harness-probe.sh`,
   `scripts/check-doc-accuracy.sh`, the site content step, and the three
   pinned counts against `docs/repo-structure.md`.
4. It waits for both groups. A group that failed has its `FAIL` lines and its
   last lines printed. The command exits 1 if any part failed and names the
   failed parts on its last line.

Nothing stops at the first failure after step 1, so one run reports every
failed part. `tests/test-shared-structure.sh` is not in it: it checks an
installed home and fails under a throwaway one. `test.timeout_sec` is 5400;
the driver suite alone takes 40 to 46 minutes on the planning host.

## Phases

One. The five parts are independent and small, `test.command` is the same for
any split, and the driver suite alone is most of its time: a second phase
would add one more full run and one more review for no gain in safety.

## Risks

- **A stop the routing rules used to act on now parks.** Any driver stop that
  is not `build_session_error` or `provider_unavailable` is no longer
  searched. That is the point for quoted words; it would be a regression only
  if the driver reported a provider failure under another reason. Read at
  `19ed7b1`: it does not. A later driver reason for a provider failure must
  be added to FR-1's second row.
- **The note text is the routing decision's journal text.** The final review
  should check that the recorded decision (which recovery replays) carries
  the same text as the park.
- **Text checks in the suites** (spec.md, "Constraints"): a refactor that
  moves a pinned line fails a suite that looks unrelated.
- **A moved file counts in full** against the packet's 400-line budget
  (spec.md, decision 3).
- **`read -d ''` and file names with a newline.** The listing is
  NUL-separated, so such a name is one record; the refusal message then
  holds a newline. Nothing parses that message.
- **The recovery record is new text in a committed file.** A search found
  nothing that parses it: `scripts/validate-collaboration.sh` reads
  `build-review.md` and `plan-consult.md`, and Session Analytics lists
  `collaboration/*.md` as evidence files by name. The final review should
  confirm that.
- **Two groups run in the background in `test.command`.** They share the
  tree read-only; step 1 is kept apart because `scripts/generate.sh` removes
  and rewrites files under `adapters/` that the driver suite reads.
