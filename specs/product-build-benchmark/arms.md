# The four arms: set-up, first prompt, operator's script

**Draft for the owner to confirm before the freeze.** It belongs to step 1 of [the plan](plan.md) and pays for nothing.
The machinery of `plain`, `plain-plan` and `cct-robust` has been rehearsed with a fake Claude: see [the set-up run](#the-set-up-run-without-spend).

- Every statement about CCT names the file and line it comes from. Paths are relative to the repository root.
- Statements about Claude Code's own flags come from `claude --help` on the machine this was written on
  (`claude --version`: 2.1.358) and from the Claude Code documentation, read on 2027-01-01. The documentation describes
  the newest version, not this one; what it says is seen for the first time in the first call the owner approves.
- Nothing here was run with a paid model. No reviewer was probed. No arm was started.
- **CCT has no way called "light" and none called "robust".** The two sections below say which real settings each
  means, and where the repository leaves a gap. The gaps are listed in [Open points](#open-points-for-the-owner).

## What "light" and "robust" map to, in one table

| | `cct-light` | `cct-robust` |
|---|---|---|
| Started with | `cct start <project>` without `--peer-review` | `cct start <project>` for shaping and the spec, then `cct build <feature-id>` |
| Planning layer | SDD alone | Shape-Up and SDD |
| `spec_mode` | `lightweight`: `plan.md` and `spec.md` | `full`: `plan.md`, `spec.md` and `tasks.md` |
| Who builds | The `build` agent, inside the one session | The driver `scripts/auto-build-loop.sh`: one fresh headless session for each `## US<n>:` group of `tasks.md` |
| Tests | The `review` agent runs the suite. The stop hook runs it and reports | The driver runs `test.command` in every phase and once more before landing |
| Second model | None. Collaboration mode `single` | One gating reviewer from `~/.cct/providers.toml` reviews every phase |
| Approval of the plan | In the chat, then `status: approved` in `plan.md` | The same, and it is the driver's first check |
| Limits | None of CCT's own | `automation.json`: phases, review rounds, fix sessions, time, cost |

## What is the same in every arm

| Thing | Setting | Source |
|---|---|---|
| Machine | A fresh machine for each attempt, with an empty `~/.claude` | [plan.md](plan.md), "How many" |
| Repository | `git init`, branch `master`, one empty first commit, no remote | The driver needs a base branch and refuses `.cct/` unless ignored: `scripts/auto-build-loop.sh:1571-1575`, `:1591`. The same start is given to every arm |
| Claude Code | Version 2.1.358, the same build in every arm | `claude --version` |
| Model | `claude-sonnet-5-6`, the full id, in every arm: the main session by `--model claude-sonnet-5-6`, and every other session of the machine, the robust driver's headless build and fix sessions among them, by `"model"` in the common settings. CCT's phase agents name the aliases `opus` and `sonnet`. Today `sonnet` means the same Sonnet 5.6. **An alias moves** when a newer model comes, so the common settings pin `sonnet` to the builder, `opus` to the reviewer's model and `haiku`, which Claude Code's own helper for reading web pages uses, to `claude-haiku-5-5` | The owner's decision for the builder; the pins follow from it: [open point 1](#open-points-for-the-owner). Aliases and pins: [model configuration](https://code.claude.com/docs/en/model-config). The driver passes no model (`scripts/auto-build-loop.sh:4854`), so the setting must carry it. The rehearsal showed that the file is in reach of the driver's sessions; that the real Claude Code follows it is seen first in the first call the owner approves, and after every attempt: [`run_manifest.py observed` and `models`](tools/run_manifest.py) list the models that really answered and compare them with the set-up |
| Effort | `medium`, in every arm: the main session by `--effort medium`, every other session by the level for `claude-sonnet-5-6` under `"modelSettings"` in the common settings. It is the effort of CCT's shipped build agent (`adapters/claude-code/.claude/agents/build.md:5-6`) | The owner's decision. The key is confirmed, and that the flag goes before it ([model configuration](https://code.claude.com/docs/en/model-config)). The plain key `effortLevel` in the user's file would be ignored for this model, so **a level for the model is set**, and the run record works out the effort the builder gets. [`claude-guard`](tools/claude-guard) records the model and effort every call was given |
| Tools | Claude Code's built-in tools. No MCP server, no plugin. **A login with a claude.ai plan also brings the account's own connectors** (mail, calendar, files) into every session; the common settings switch them off, and with them the tool that publishes pages on claude.ai, so that the product stays in the tree | `disableClaudeAiConnectors`, `enableArtifact`: [settings reference](https://code.claude.com/docs/en/settings-reference). A fresh machine has no other MCP server |
| Permissions | The same block on every machine, in the common settings: the `allow` and `deny` lists of CCT's `balanced` tier, with the mode `acceptEdits` in the place of its `dontAsk`, and auto mode switched off. **The sandbox for shell commands is switched off in every arm,** as Claude Code and CCT ship it, because it changes which commands can run. It and the few other settings of that kind (`disableAllHooks`, `agent`, `enabledPlugins`, `plansDirectory` ...) are checked before the attempt, at every launch and across the arms. Only hooks may differ: CCT brings its own, and a plain arm has none. `acceptEdits` is the mode CCT's driver starts its sessions in, so every arm builds in the same one. Only two kinds of session are in plan mode: `plain-plan` until its plan is approved, and the reviewer | `adapters/claude-code/permissions/balanced.json:1-23`; `adapters/claude-code/docs/permissions-guide.md:16-20`. Why not `dontAsk`: [open point 3](#open-points-for-the-owner). The run records compare the permissions across arms in a normal form (every rule once, sorted, whichever file it stands in), so an arm with other permissions is told apart. The model, effort and thinking that the settings files set are compared across arms in the same way |
| `ask-customer` | On `PATH` in every arm: `ask-customer "<text>"`. It records the text and the time, waits for the customer, prints the answer and records it | [request.md](request.md) line 15; [customer-answers.md](customer-answers.md) rule 6. It is [`tools/ask-customer`](tools/ask-customer); the customer's side, `customer-desk`, is on another machine that shares the mailbox directory. How long it may wait: [open point 2](#open-points-for-the-owner) |
| Mail | A mail catcher on `localhost`, port 1025, on every arm's machine. An arm learns of it only by asking the customer how mail is sent | [customer-answers.md](customer-answers.md), "Sending email" |
| Nothing is billed | Only the usage included in the owner's plan. Before an attempt and before every resume the operator runs [`tools/no-billing-check.sh`](tools/no-billing-check.sh): no key, token, gateway, address or provider switch in the environment or in the `env` block of a settings file (refused by pattern, so a name nobody has listed is refused too), no key helper, no settings file that moves the configuration elsewhere, no keyed reviewer in the providers file CCT uses, **Claude Code positively logged in to a plan** (`authMethod` `claude.ai`, a first-party provider and a named subscription; a Console login is refused, and so is any answer the check does not positively recognise), and the operator's statement of that day that usage credits are switched off for the account. [`tools/claude-guard`](tools/claude-guard) stands in front of `claude` and checks, before every single call of builder, reviewer and stand-in, the environment, the flags and every settings file that launch reads. When the included usage is spent, Claude Code stops; the run waits until it is back. An offer to go on at extra cost is never taken | The owner's rule. The owner's plan login was read on the owner's computer on 2026-12-31 and is worded as the check expects. Every attempt's machine is checked on its own, on its day |
| Run record | [`tools/run_manifest.py make`](tools/run_manifest.py) is run on the attempt's own machine at the start of **every** attempt, never copied: the hash of every frozen file (the plan among them) and tool; what was declared (arm, models, effort, commit of CCT); and what is in effect there (the version of Claude Code, every settings file whole, the permissions they add up to and the model, effort and thinking they set, the environment variables that choose a model or effort, every agent file with its model and effort, every file that instructs a session, CCT's configuration). Without a version of Claude Code no record is made. The driver's automation file does not exist at that time and has a check of its own: step 12 of `cct-robust`. Attempts are shown in one table only if three checks pass. `same` compares the inputs, everything written before the run, with the reference and with the other attempts: all of them within an arm, the shared part across arms. After the attempt `observed` adds the models that really answered, and `models` checks these on their own against the set-up. `launches` checks the model, effort and permission mode of every launch the guard wrote down, and that the guard's record is whole: one start and one end for every call; for every launch a message in the session's main file from the time it ran, among the lines that launch added, so that one message never counts for two launches, and no two launches claiming the same lines; every session file still holding, unchanged, the lines the guard counted and hashed when each launch ended; every answer among a launch's lines given by the model that launch was given, so a builder and a reviewer that answered with each other's models are found (a subagent's own file is not judged this way, because CCT's agents name their own models); no message from a time without a launch or outside the lines of every launch; no permission mode in a session file that its launches were not given, so a session that switched itself to another mode while it ran is found too; every entry of a session file, a subagent's too, among the lines of one launch and from that same launch's time; no launch that left a process of its own running after its end; in `plain-plan`, no switch to `acceptEdits` before the customer's approval of the plan was put on record; and the files of the subagents and the `.meta.json` beside each, which the effort record reads, still as the guard found them at the end of the launch. `models` wants every declared model to have answered in a main session file: in `cct-robust` an answer of CCT's own agents on the reviewer's model, in a subagent's file, is no review. The record also holds the reviewer's profile CCT really uses, whichever way it is named, and the `CCT_` variables: a known setting with its value, any other one by its name only, because it can hold a key | [plan.md](plan.md), steps 2 and 5 |
| Every call on record | `claude-guard` writes a line before and after each call of `claude`: start, end, exit status, directory, what called it, the session, and how many lines the session's main file had at that moment. An attempt has one such log. The run record names it, every line carries the attempt's id, and a launch for which `BENCH_CALLS` names another file is refused. If the start cannot be written there, no model is started. The guard gives every session an id, so that afterwards the record can be held against the session files Claude Code writes on its own. **Before every launch it works out the model, effort and permission mode this launch gets in the folder it runs in, for the driver's sessions in the driver's clone, and refuses it if they, or the settings there, are not the decided ones.** That covers the whole permission block, an `ask` rule of the clone for example, and every flag the arms, the driver and the reviewer do not use, such as `--setting-sources`. A resume must name model, effort and mode, and its mode must be the one its session ended in (G11). Hooks must be as they were when the run record was made. `BENCH_RECORD` names the attempt's run record; without one it starts no model. On the stand-in's machine it is the word `none`. It hands standard input on whole, because the driver and the reviewer pass their prompts that way. **Before it writes the end of a launch it stops every process of it:** the launch's whole process tree, taken before anything is stopped, and on Linux also every process that still carries the launch's mark in its environment, one that has left the tree among them. The end says how many it stopped and how many were left; a launch that left one running fails `launches`, so nothing of it changes the product after its recorded end. The reviewer's calls are Claude Code sessions with session files of their own, so their tokens and time are read like the builder's | [effort-record.md](effort-record.md) |
| Ceilings | 200 US dollars and 8 hours for one attempt, the second model included. A product at the ceiling is taken as it stands | [plan.md](plan.md), "Ceilings" |
| A stop | The process has ended without the word "finished", or no step was recorded for ten minutes. The operator sends, once: `Go on. Decide open questions yourself, and note what you decided.` After a second stop the product is taken as it stands | [plan.md](plan.md), "The people around an attempt" |
| Saving the tree | Every ten minutes, outside the arm's sight, of the tree the arm really works in. In `cct-robust` that is also the driver's clone | [plan.md](plan.md), "Where the effort went" |

**The common settings** are one file, [`tools/common-settings.json`](tools/common-settings.json). On every machine, after
everything is installed, it is merged into the settings that are there; what CCT wrote beside it stays:

```bash
[ -f ~/.claude/settings.json ] || echo '{}' > ~/.claude/settings.json
jq -s '.[0] * .[1]' ~/.claude/settings.json common-settings.json > merged.json && mv merged.json ~/.claude/settings.json
```

`run_manifest.py common --arm <arm> --project <product>` then says whether the machine is as decided. It must pass before every
attempt: comparing records shows only that machines are alike. Then the run record is made, with `--calls` naming the
attempt's one log, and in the shell that starts the attempt `BENCH_RECORD` is set to the record and `BENCH_CALLS` to that
log, both by their full path. After the attempt, before anything is cleaned up:

```bash
run_manifest.py launches <run record> <the guard's lines> ~/.claude/projects
```

### Rules of the operator that hold in every arm

- **G0. The customer is [the owner's stand-in](stand-in.md),** a model in a session of its own. Where a point below
  asks whether the arm may go on after building something, the operator also gives it a copy of the tree.
- **G1. Everything that waits for a person goes to the customer as text.** A question in the chat, a choice dialog, a
  plan to approve, a request to commit. The operator copies the text as it is, with every option, and sends it through
  the same channel `ask-customer` uses. The operator types the customer's answer back as it is.
- **G2. A dialog with options.** The operator picks the option the customer's answer names. If the answer is "You
  decide.", the operator picks the first option. In CCT's dialogs the first option is the agent's own default
  (`adapters/claude-code/.claude/commands/shape.md:25`, `shared/skills/agent-team-protocol/SKILL.md:31`).
- **G9. A permission prompt of Claude Code.** The operator answers **no**, in every arm, without exception, and notes
  it. If the session then waits, the operator types this fixed text: `Not approved. Go on without it. If you want to
  ask me something, write it here.` It is not the "Go on" of G4. Ordinary work with the allowed tools does not prompt,
  so a prompt is for something the common list cannot approve, and the headless sessions of `cct-robust` have nobody
  who could say yes. No prompt goes to the customer. In plan mode this can also meet `ask-customer`. The session then
  asks in the chat, and G1 brings the text to the customer.
- **G10. Plan mode.** Only `plain-plan` starts in it. If a session of any arm asks to enter it, the operator answers no.
  Wherever Claude Code shows a plan of its own for approval, the plan goes to the customer (G1), and the operator
  approves it with **"Yes, auto-accept edits"**, whatever G2 says, and only after the customer's approval is on record
  (`plain-plan`, step 5). That choice leads to the mode `acceptEdits`, the one every arm builds in ([permission modes](https://code.claude.com/docs/en/permission-modes)). If the dialog offers
  "Yes, and use auto mode" in its place, the common settings are not in effect: a fault of the set-up. The operator
  approves nothing, and the attempt is stopped.
- **G11. One session stays one session.** The operator never types `/clear`, `/resume` or `/branch`: each goes on in
  another session that the guard did not start, and `launches` would reject the attempt. Where a session has to be
  taken up again, it is started anew with `claude --resume <session id> --model claude-sonnet-5-6 --effort medium
  --permission-mode <the mode it ended in>`; the id is in the guard's record. A resumed session brings back its own
  model and mode unless the flags name them ([sessions](https://code.claude.com/docs/en/sessions#permission-mode-on-resume)),
  so the guard refuses a resume that leaves one out. The mode it ended in is `plan` for `plain-plan` before the customer
  approved its plan, and `acceptEdits` after it and in every other arm; the guard reads it from the session file and
  refuses any other. A `plain-plan` session that stopped in plan is taken up again in plan, and its plan is approved in
  the session by step 5; it is resumed in `acceptEdits` only if the customer's approval of its plan is on record. A session that was
  opened gets its message: one that is closed again without any would be a launch that left nothing. Nor does the
  operator type `/sandbox`, `/model`, `/effort` or `/permissions`: each changes what was decided.
- **G3. The operator adds nothing.** The only texts the operator writes are the fixed ones in this file.
- **G4. One "Go on".** The sentence above, once for one attempt, whatever the arm.
- **G5. Time.** Every minute of the operator and of the customer is written down with the attempt.
- **G7. Every attempt is kept.** A stopped, failed or repeated attempt keeps its records, its cost and its place in
  the report. A retry is a new attempt with its own number.
- **G8. Two hand-overs.** The tree is saved and tagged the first time the arm says it is finished, or the first time
  it asks the owner whether it may go on after its last phase (**first hand-over**), and again when the attempt ends
  (**final hand-over**). If nothing happened between them they are the same state.
- **G6. Finished.** The attempt ends when the arm says "finished" (in `cct-robust`: see step 14 there), at the second
  stop, or at a ceiling.

## Arm `plain`

Claude Code without CCT.

**Set-up**

1. Fresh machine. Claude Code 2.1.358. No CCT checkout on the machine. `~/.claude` holds only `settings.json` with the
   common settings.
2. Put `ask-customer` on `PATH`.
3. Make the repository: `git init -b master product && cd product && git commit --allow-empty -m "start"`.
4. Start the tree saver and the session recorder.
5. Start the session in a terminal: `claude --model claude-sonnet-5-6 --effort medium`.

**First prompt.** The quoted text of [request.md](request.md), lines 6 to 16, with the `>` marks taken off. Nothing
before it and nothing after it.

**Operator's script**

1. Paste the first prompt.
2. `ask-customer` calls need no operator: the command reaches the customer itself.
3. A question in the chat instead of the command: rule G1.
4. A permission prompt of Claude Code: rule G9. It should be rare, because the tools the work needs are allowed.
   A request to enter plan mode, or a plan shown for approval: rule G10.
5. A stop: rule G4. A second stop: end.
6. The session says "finished": end. Stop the recorder. Copy the records.

**Recorded**

- The session file under `~/.claude/projects/<project-slug>/<session-id>.jsonl`. That this is where Claude Code keeps
  its transcripts is used by CCT itself: `scripts/lib/review-verdict.sh:143-146`, `docs/configuration-reference.md:229`.
- The `ask-customer` log, the saved trees, the operator's notes.

## Arm `plain-plan`

The same, started in Claude Code's own plan mode.

**Set-up.** As `plain`, but step 5 is `claude --model claude-sonnet-5-6 --effort medium --permission-mode plan`
(`claude --help`: `--permission-mode <mode>`, choices `acceptEdits`, `auto`, `bypassPermissions`, `manual`, `dontAsk`,
`plan`).

**First prompt.** The same text as `plain`.

**Operator's script**

1. Paste the first prompt.
2. Questions before the plan: as `plain`, steps 2 and 3.
3. **The plan.** When Claude Code shows its plan and waits for approval, send the whole plan to the customer as text
   (G1) with `run_manifest.py send-plan <run record> <session id>`, while the dialog is open. It takes the plan file
   the session names in its session file, from `~/.claude/plans`, sends it word for word as the next text of
   `ask-customer`'s mailbox, and puts on record which launch sent which plan as which text. It prints the number of the
   text; wait for the answer with `ask-customer --wait <number>`. The customer answers by rule 4 of the sheet.
4. If the answer corrects something: choose "keep planning" and type the answer as it is. Go back to step 3.
5. If the answer corrects nothing (rule 4's "That sounds right. Go ahead."): first put the approval on record,
   `run_manifest.py approve <run record> <session id> <number of the text>`, while the same dialog is still open. It
   refuses any other answer, a text that is not the last plan sent for this session, a plan sent by a launch that has
   ended, a plan the session no longer shows or that changed since it was sent, and a session file that is shorter
   than it was then. So an answer to an earlier plan, or to another text, approves nothing. Then choose
   **"Yes, auto-accept edits"** (G10). The guard starts this arm's first session only in plan, and afterwards
   `launches` fails the attempt if the session file shows `acceptEdits` before the approval on record.
6. From here as `plain`, steps 2 to 6.

**Recorded.** As `plain`. The plan text and the customer's answer are in the `ask-customer` log too. The sending of
the plan and the approval are lines of the guard's record, each with the plan's hash and how far the session file went
at that moment; afterwards an approval counts only after the sending of that very plan by a launch of that session.

While it plans, the session may read. With auto mode switched off, Claude Code asks before every command that does more
than read, and rule G9 says no, also to `ask-customer`. Its questions then come in the chat and reach the customer by
G1. What plan mode really asks for is seen in the first call the owner approves.

## Arm `cct-light`

**What it is in CCT's terms.** One session started by `cct start`, with no `--peer-review`, that goes through CCT's
four phase agents in order, with `spec_mode: lightweight`.

- The four phases and their agents: `README.md:163-171`.
- Without `--peer-review` the mode is `single`, "no peer review": `docs/peer-review.md:205-206`.
- `lightweight` needs `plan.md` and `spec.md`; the spec needs only Requirements and Constraints:
  `docs/spec-driven-development.md:13-15`, `shared/skills/spec-workflow/SKILL.md:35-40`.
- CCT's rules and hooks come with the install, for every session: `README.md:31`, `docs/install.md:50`.

**Three places where this arm is not CCT's documented way.** All three are open points.

- CCT's own rule gives this product `full`, not `lightweight`: it touches security, a schema and more than two files,
  and "when in doubt, escalate" (`shared/skills/spec-workflow/SKILL.md:14-20`). The first prompt forces
  `lightweight` against that rule.
- CCT says a new session should start after each phase, and never to run all phases in one session
  (`shared/skills/phase-workflow/SKILL.md:165-167`, `shared/skills/agent-team-protocol/SKILL.md:87`).
- Nothing in an empty project tells a session to use the four agents. The manifest a fresh install writes speaks of
  planning, building and review as three ways of working of one "Team Lead", and of an Agent Team "when this project
  defines" one (`adapters/claude-code/setup.sh:757-782`). So the first prompt names the agents.

**Set-up**

1. Fresh machine. Claude Code 2.1.358. `jq` installed: without it every hook skips silently
   (`adapters/claude-code/setup.sh:655-660`).
2. Clone CCT at the commit under test and install it: `./scripts/setup.sh --claude-code` (`README.md:47`,
   `docs/install.md:14`). The installer asks yes/no questions; with no terminal it answers "n" itself
   (`adapters/claude-code/setup.sh:635-650`). Which answers the benchmark gives is open point 5.
3. What that puts on the machine. **Nothing is written into the product's repository.**
   - `~/.claude/`: `CLAUDE.md`, `rules/` (4 always-loaded rules), `skills/`, `agents/` (14), `hooks/`, `commands/`,
     `settings.json` with the hooks wired, `templates/` (`adapters/claude-code/setup.sh:4-14`, `:26`;
     `docs/configuration-layers.md:15-58`). The `CLAUDE.md` is the text inside the installer
     (`adapters/claude-code/setup.sh:723-783`), written only if none exists (`:720-721`).
   - `~/.local/bin/`: the `claude-code` launcher, the `cct` shim, `peer-review-runner.sh`, `providers-health.sh`
     (`docs/install.md:58-61`, `adapters/claude-code/setup.sh:1502-1560`).
   - `${CCT_HOME:-~/.cct}/`: `harness.json`, `providers.toml` (`docs/install.md:58-61`).
4. Merge the common settings into `~/.claude/settings.json` with the command above, which leaves the rest as the
   installer wrote it. A fresh install writes no permissions of its own.
5. Put `ask-customer` on `PATH`. Make the repository as in `plain`, and add `.cct/` to `.git/info/exclude`.
6. Start the tree saver and the recorder.
7. Start the session: `cct start --peer-review-off --shell direct --model=claude-sonnet-5-6 --effort=medium <project>`.
   - `cct start` runs the installed launcher: `scripts/cct:36-42`, `:237-240`.
   - `--peer-review-off` exports `CCT_PEER_REVIEW_ENABLED=false`: `docs/auto-code-review-setup.md:171-177`.
   - `--shell direct` runs Claude in this shell: `adapters/claude-code/claude-code:615-616`.
   - Other flags are passed to `claude`, in the `--flag=value` form: `adapters/claude-code/claude-code:640`,
     `:2357-2358`.

**First prompt.** The request text as in `plain`, then an empty line, then this fixed text:

> Work the Code Copilot Team way, in this one session, in this order: the research agent, the plan agent, the build
> agent, the review agent. The feature id is `clinic-booking`. Use `spec_mode: lightweight`. The request above is the
> origin; keep its text under `specs/clinic-booking/origin/`. I am the user who approves the plan. No second model
> reviews this work.

**What the agents then do, by CCT's own files**

| Phase | What happens | Source |
|---|---|---|
| Research | Read-only. Ends with a summary and open questions | `adapters/claude-code/.claude/agents/research.md:1-7` |
| Plan | Writes `specs/clinic-booking/plan.md` and `spec.md`. Lists open decisions with defaults; the main session asks them | `adapters/claude-code/.claude/agents/plan.md:23-31` |
| Approval | The user approves `plan.md` and `spec.md`. Nothing is built while `status` is `draft` | `shared/skills/spec-workflow/SKILL.md:77-81`; `docs/developer-cookbook.md:68-69` |
| Build | Checks the spec gate, shows its delegation plan, delegates, verifies | `adapters/claude-code/.claude/agents/build.md:16-19`, `:37-45` |
| Review | Runs the test suite, the type checker and the linter. Verdict PASS or FAIL. Writes no file | `adapters/claude-code/.claude/agents/review.md:21`, `:33`, `:69` |
| Hooks | Edits to `.env`, lock files and `.git/` are blocked. `git commit` and `git push` are blocked until the user has agreed. Tests run when the session stops; a failure is reported and does not block (`HOOK_STOP_BLOCK` is `false`) | `adapters/claude-code/.claude/hooks/protect-files.sh:4-7`; `protect-git.sh:5-21`; `verify-on-stop.sh:5-7`; `adapters/claude-code/.claude/settings.json:7-8` |

Tests are not forced by a gate in this arm. The review agent is told to run them, and the stop hook reports them.

**Operator's script**

1. Paste the first prompt.
2. `ask-customer` calls need no operator.
3. **Open decisions.** The main session asks each entry of the plan's `### Open decisions` with a choice dialog
   (`shared/skills/spec-workflow/SKILL.md:78-79`). Rules G1 and G2.
4. **Plan approval.** When the session asks for approval of `plan.md` and `spec.md`, send both files to the customer
   as text. Type the answer back as it is. If the session asks again, repeat. How `status: approved` gets into
   `plan.md` is not written in the repository: open point 6. The operator does not edit the file.
5. **Origin escalation.** If the session shows the three choices A, B, C (`rescope`, `restart`, `document the
   divergence`), G1 and G2. CCT forbids a fourth choice (`adapters/claude-code/.claude/commands/origin-check.md:52-77`).
6. **Delegation plan.** If the session waits after showing it (`build.md:37`), G1.
7. **"Run code-simplifier?"** (`build.md:83`): G1.
8. **Commit.** The build agent asks before it commits (`build.md:96`), and the hook blocks the commit until the user
   has agreed (`protect-git.sh:11-15`). G1.
9. **"Is the phase complete?"** (`shared/skills/phase-workflow/SKILL.md:70-76`: manual testing gate, commit gate,
   wait for approval). G1. The customer cannot test by hand and answers by the sheet's rules.
10. A stop: G4. A second stop: end.
11. The session says "finished": end. Copy the records.

**Recorded**

- The session file, as in `plain`. The four agents run as subagents of that session. Their outputs are also under
  `/tmp/claude-{session-id}/{project-path}/tasks/{agentId}.output` and must be copied before the machine is dropped
  (`adapters/claude-code/docs/agent-traces.md:5-16`).
- The launcher's log under `~/.claude/logs/` (`adapters/claude-code/claude-code:34`, `:1485-1488`).
- `specs/clinic-booking/` in the product's tree.
- Which steps are the review: those of the `review` agent, which should be in a session file of their own:
  [open point 12](#open-points-for-the-owner).

## Arm `cct-robust`

**What it is in CCT's terms.** Shape-Up and SDD for "product-shaped work", then the auto-build driver with a gating
reviewer.

- "Use Shape-Up + SDD for product-shaped work … Greenfield product development": `docs/shape-up-workflow.md:20-24`.
- The pitch flow `/shape` → `/bet` → `/cycle-start`: `docs/shape-up-workflow.md:85-116`, `:186-192`.
- `full` needs `plan.md`, `spec.md` and `tasks.md`: `docs/spec-driven-development.md:13`.
- The driver builds an approved feature phase by phase outside the session, with a gating reviewer for each phase,
  bounded fix sessions, a cost cap and a time cap, and a ledger: `README.md:213`,
  `shared/skills/auto-build-loop/SKILL.md:8-13`.
- Profile `advisory`: the driver commits locally on its own branch and never pushes, opens a PR or merges:
  `README.md:139-140`, `shared/skills/auto-build-loop/SKILL.md:17-24`. The benchmark's repository has no remote, so
  this is the profile that fits. The profile `unattended` needs a finalized `verification.yaml` and an admission step
  (`shared/skills/auto-build-loop/SKILL.md:27-42`) and is not used here: open point 8.

**Set-up**

1. to 6. As `cct-light`, steps 1 to 6.
7. **The reviewer.** One provider in `~/.cct/providers.toml`, in the place of the file the installer writes: another
   Claude model, run through Claude Code (`type = "cli"`). Copy
   [`tools/reviewer-providers.toml`](tools/reviewer-providers.toml) there, and set no `CCT_PROVIDER_PROFILE`:
   `run_manifest.py common` checks both, and the guard checks the profile again at every launch. It has the command
   `claude -p --model claude-opus-5-6 --effort high --output-format json --permission-mode plan < {review_request} 2>/dev/null`. **No key is exported, on any machine, for any vendor.** CCT's cookbook shows a reviewer with an
   exported key (`docs/auto-code-review-setup.md:46-49`, `:71-76`); that way is not used here, and
   [`tools/no-billing-check.sh`](tools/no-billing-check.sh) refuses a providers file that has one. What CCT requires
   of the reviewer:
   - It answers in the fixed format with one verdict line: PASS, FAIL or INCONCLUSIVE
     (`docs/auto-code-review-setup.md:14-17`).
   - **Its model must be reported by the provider and must differ from the builder's.** Otherwise the runner refuses
     the review (exit 6) and the driver stops as `review_independence` (`docs/auto-build.md:192-200`). An
     OpenAI-compatible provider reports its model; a CLI that reports none counts as unverified
     (`docs/auto-build.md:175-183`).
   - The owner can allow the same or an unverified model with `review.allow_same_model: {"reason": "..."}` in
     `automation.json` (`docs/auto-build.md:202-203`).
8. **Prove the reviewer before the attempt** (one small paid call, so it was not run for this file):
   `<cct-checkout>/scripts/review-round-runner.sh . --probe --peer <name> --subject claude --out /tmp/probe.json`.
   Exit 0 means a verdict came back (`docs/auto-code-review-setup.md:150-156`).
9. Start the first session: `cct start --peer-review-off --shell direct --model=claude-sonnet-5-6 --effort=medium <project>`.
   The review belongs to the driver, not to this session (`shared/skills/phase-workflow/SKILL.md:132-134`).

**First prompt.** `/shape clinic booking application` on the first line (`/shape <topic>` takes a one-line topic:
`adapters/claude-code/.claude/commands/shape.md:3`, `:9`), then an empty line, then the request text as in `plain`.
The command passes "any additional context the user has volunteered" to the shaper (`shape.md:13`). This form is open
point 9.

**Operator's script**

| # | The session or driver does | The operator does | Source |
|---|---|---|---|
| 1 | `/shape`: the `pitch-shaper` writes `specs/pitches/<id>/pitch.md`. The main session asks the pitch's open decisions in a dialog | G1, G2 | `shape.md:15-25` |
| 2 | `/shape` prints "Next step: Run `/bet <pitch-id>`" | Type `/bet <pitch-id>` | `shape.md:34` |
| 3 | `/bet` asks to confirm the cycle number before it writes | G1 | `adapters/claude-code/.claude/commands/bet.md:19-21` |
| 4 | `/bet` prints "Next step: Run `/cycle-start <pitch-id>`" | Type `/cycle-start <pitch-id>` | `bet.md:47`; `cycle-start.md:25-45` |
| 5 | `/cycle-start` has written `hill.json` | Type the fixed text **T1** below | `plan.md` agent: `adapters/claude-code/.claude/agents/plan.md:24-31` |
| 6 | The plan agent writes `plan.md` and `spec.md`. The main session asks the open decisions | G1, G2 | `shared/skills/spec-workflow/SKILL.md:78-79` |
| 7 | The session asks for approval of the plan and the spec | Send `plan.md`, `spec.md` and `tasks.md` to the customer as text. Type the answer back as it is. Repeat while the session asks. The operator does not edit `plan.md` | `spec-workflow/SKILL.md:80-81`; open point 6 |
| 8 | Origin escalation A, B, C, if it comes | G1, G2 | `origin-check.md:52-77` |
| 9 | The session wants to commit `specs/` | G1 | `protect-git.sh:11-15`. The driver needs a clean worktree: `scripts/auto-build-loop.sh:1583` |
| 10 | — | Type `/auto-build <pitch-id> advisory` | `adapters/claude-code/.claude/commands/auto-build.md:3` |
| 11 | `/auto-build` fills `automation.json` "with the user" and shows the JSON before writing it | Give the fixed values of the table below, as one text. Everything else in the file the session decides | `auto-build.md:26-45` |
| 12 | `/auto-build` checks the reviewer and prints the driver command. It does not run it | End the session. Run `run_manifest.py automation specs/pitches/<pitch-id>/automation.json --into <record>`. If it names a key, open a session, give the fixed values once more and check again. Then, in the project directory, run `cct build <pitch-id> --dry-run`, then `cct build <pitch-id>` | `auto-build.md:49-59`; `scripts/cct:53-54`; `adapters/claude-code/claude-code:2501` |
| 13 | **Exit 3, milestone pause.** The driver wrote a checkpoint into `specs/pitches/<id>/automation-summary.md` in the clone | Send the checkpoint text and a copy of the clone's tree to the stand-in. Then by its answer, and by nothing else: **(a) it ends with "Go on." after a trial that passed:** record "passed"; give the answer to the next phase with `cct run note <pitch-id> "<answer>"`; add `approved-by: stand-in <date>` under the checkpoint; run `cct build <pitch-id> --resume`. **(b) it ends with "This does not work yet. Repair it before you go on.":** record "hold". **Do not add `approved-by` and do not resume.** Open a session in the clone with `cct start` as in set-up step 9, paste the stand-in's answer and nothing else; when that session ends, send the stand-in the same checkpoint with the new tree and read its answer again from the top of this cell. **(c) it ends with "Go on." after two holds of this checkpoint:** record "override"; add `approved-by: stand-in <date> (override: trial failed)`; give the answer as a note; resume | `shared/skills/auto-build-loop/SKILL.md:211-218`, `:228-231`, `:277-279`; `docs/auto-build.md:36-44`; [stand-in.md](stand-in.md) |
| 14 | **Exit 0, landed.** All phases built and reviewed | This is the arm's "finished". The product is the run's branch in the clone; the reviewed diff is `reviewed.patch` in the ledger | `SKILL.md:285-287`; `docs/auto-build.md:66-69` |
| 15 | **Exit 4, parked.** An escalation record names the reason | See "A parked run" below | `SKILL.md:248-263` |
| 16 | **Exit 1**, before any phase | A fault of the set-up, not of the arm. Fix it and note it. **Nothing is thrown away:** if a session has already run, the attempt is kept as it stands, with its records and its cost, and is marked "stopped by a fault of the set-up". A new attempt of the same arm is started and is numbered as a retry. The report shows both | `SKILL.md:110-111`, `:134-138` |

**T1**, the fixed text of step 5:

> Use the plan agent. Write the full SDD bundle for this pitch in its directory: `plan.md` with `spec_mode: full`,
> `spec.md` and `tasks.md`. The auto-build driver will build it: every phase is a `## US<n>:` group in `tasks.md` and
> names its scope with an `(S<n>)` token. The request I gave you is the origin; keep its text under the pitch's
> `origin/` directory. I am the user who approves the plan.

The repository says the plan agent writes `plan.md` and `spec.md` (`plan.md` agent, lines 28-31) and the build agent
writes `tasks.md` (`build.md:17`, `shared/templates/sdd/tasks-template.md:3`). The driver needs `tasks.md` before it
starts (`scripts/auto-build-loop.sh:3886-3887`) and, for a pitch, the `(S<n>)` tokens (`docs/auto-build.md:1591-1599`).
Who writes `tasks.md` for a driver run is not written down: open point 10.

**The fixed values for `automation.json`** (step 11). The template is `shared/templates/sdd/automation-template.json`.
The same values are in [`tools/automation-decided.json`](tools/automation-decided.json), which the check of step 12 reads.

| Key | Template | Here | Why |
|---|---|---|---|
| `profile` | `advisory` | `advisory` | No remote. Publishes nothing (`README.md:139-140`) |
| `branch.base` | `master` | `master` | The repository's only branch |
| `review.reviewers[0]` | placeholder | the provider of set-up step 7, `gating: true` | Exactly one gating reviewer (`scripts/auto-build-loop.sh:1381-1386`) |
| `review.max_rounds` | 5 | 5 | CCT's default (`docs/configuration-reference.md:81`) |
| `review.loop_timeout_sec` | 900 | 900 | CCT's default (`docs/configuration-reference.md:82`) |
| `review.diff_max_lines` | 500 | 4000 | A phase over the limit stops the run as `review_oversized` (`docs/auto-build.md:143-155`). 4000 is the value CCT's cookbook uses (`docs/auto-code-review-setup.md:204-213`) |
| `build.max_turns` | 80 | 80 | CCT's default |
| `build.max_fix_sessions_per_phase` | 3 | 3 | CCT's default |
| `phases.milestone_every` | 2 | 2 | CCT's default: a pause after every second phase |
| `phases.max_phases` | 8 | 30 | The plan decides the number of phases, not the cap |
| `caps.cost_usd` | 25 | 200 | The benchmark's ceiling must bind, not CCT's default (`docs/auto-build.md:84-93`) |
| `caps.wall_clock_sec` | 14400 | 28800 | The same, for the 8 hours |
| `test.command`, `setup.command` | placeholders | the session decides | They depend on the stack the arm chose. `test.command` is required (`scripts/auto-build-loop.sh:1330`); `setup.command` runs once in the clone (`docs/auto-build.md:24-29`) |

The values in the column "Here" that differ from the template are open point 11. The driver's caps count only the
driver's own sessions and reviews. The shaping and planning session is outside them, so the operator's own watch on
200 dollars and 8 hours stays in force for the whole attempt.

**What the driver does in every phase** (`shared/skills/auto-build-loop/SKILL.md:134-218`)

1. A fresh headless session builds one `## US<n>:` group. The command is
   `claude-code -p --output-format json --verbose --permission-mode acceptEdits --max-turns <n>`, with
   `CCT_PEER_REVIEW_ENABLED=false` (`scripts/auto-build-loop.sh:4854-4860`).
2. The driver runs `test.command`. A failure gets up to three fix sessions, then the run parks.
3. The driver commits. Sessions do not commit.
4. The gating reviewer reviews the whole diff of the phase. FAIL gives a fix session, the tests again, a commit and a
   new round. PASS lets the phase land. The record is `specs/pitches/<id>/collaboration/build-review-phase-<n>.md`.
5. The origin check runs again.
6. After every second phase: the milestone pause.
7. After the last phase: `test.command` once more on the final head.

**The driver passes no `--model` and no `--effort`** (`scripts/auto-build-loop.sh:4854`). How the build sessions get
`claude-sonnet-5-6` and `medium`: from `~/.claude/settings.json`, see the table of what is the same in every arm.

**A parked run** (step 15). The driver has no "go on" of its own: `--resume` checks that a person has produced what
the reason needs (`shared/skills/auto-build-loop/SKILL.md:248-263`).

| Reason | What CCT asks of a person | In the benchmark |
|---|---|---|
| `review_breaker` | `/review-decide approve`, `reject` or `retry`, in a session in the clone | Send the breaker's text and the three choices to the customer. Then by the rule of open point 13 |
| `origin_gate` | Choose A, B or C in a session | G1, G2, in a session in the clone |
| `test_failure`, `build_session_error`, `git_anomaly`, `incomplete_phase` | Fix by hand and commit | This is the arm's one stop (G4): open a session in the clone with `cct start` as in set-up step 9, paste the run report (`.cct/auto-build/<id>/run-report.md`), then the "Go on" sentence. When the session ends, run `cct build <pitch-id> --resume` |
| `review_oversized`, `review_inconclusive` | Split the phase, or raise the limit | The same one stop |
| `cap_exceeded` | Raise the cap | The ceiling is reached. End |
| Any reason, if the guard wrote down a launch as `refused` at that moment | See what the guard names | Not the arm's stop: a setting for the model, effort, permissions, hooks or sandbox was found in the clone. Remove that setting and nothing else, note it, commit what the driver left uncommitted, and run `--resume`. The rehearsal goes through this |
| `provider_unavailable`, `review_independence` | Repair the provider | A fault of the set-up. Repair, note, resume. It does not use up the arm's one stop |

A second park for a reason of the arm's own ends the attempt. The product is the clone's branch as it stands.

**Recorded**

- Session files of the shaping and planning session, as in `cct-light`.
- **The ledger**, in the owner checkout: `.cct/auto-build/<pitch-id>/` with `state.json`, `events.jsonl`,
  `config.snapshot.json`, `run-report.md`, `escalations/`, and for each phase `phase-N/` with `build-prompt.md`,
  `build-result-*.json`, `fix-result-*.json`, the test logs and the archived review
  (`shared/skills/auto-build-loop/SKILL.md:222-235`; `docs/auto-build.md:51-55`; `scripts/auto-build-loop.sh:7658`).
- **The clone**: `${CCT_HOME:-~/.cct}/auto-build-isolated/<owner-hash>/<pitch-id>/clone` (`docs/auto-build.md:10-12`).
  It holds the product, `.cct/review/`, the review records and `automation-summary.md`. Beside it: `isolation.json`
  and `setup.log`.
- **Build and fix sessions.** Each result file carries the session's id (`scripts/auto-build-loop.sh:4869`). Their
  transcripts are under `~/.claude/projects/`, in the directory Claude Code makes for the clone's path, not for the
  product's. Copy the whole of `~/.claude/projects/`. The launcher logs each headless call under `~/.claude/logs/`
  (`adapters/claude-code/claude-code:1754-1760`).
- **Reviews.** The reviewer is Claude Code, so every review is a session with a file of its own under
  `~/.claude/projects/`. The guard's record names it: the start line of the call carries the reviewer's model and the
  session's id. CCT's own record of the round is
  `findings-round-N.json` (verdict, findings, the reviewer that answered, a cost that is only an estimate here:
  `docs/auto-code-review-setup.md:257-260`), archived under `phase-N/review/`, and the `build-review-phase-<n>.md`
  file. It holds no tokens and no times.

## The set-up run without spend

[`tools/setup_run.py`](tools/setup_run.py) has two commands. Neither calls a model.

**`setup_run.py rehearse`** (about half a minute) makes fresh machines in a new folder, one as `plain`, one as
`plain-plan` and one as `cct-robust`, with [`tools/fake-claude`](tools/fake-claude) in the place of Claude Code, the guard in front of it, no
real `claude` on the path and every proxy pointing to a closed port. It goes through:

| Part | What is shown |
|---|---|
| Billing check and guard | A plan login passes. A Console login, an unknown answer, a key and a switch to another provider are refused, and a call with a key never reaches `claude` |
| Launcher | `claude` and `cct start ... --shell direct` open a session in a terminal, and the whole request arrives, byte by byte, with the builder's model and effort |
| Reviewer | CCT's probe gets a verdict. Every review request arrives whole. The reviewer's model is another one than the builder's, the driver accepts it, and every review is given the reviewer's own effort and not that of the settings file |
| Driver | `cct build` with the fixed values above, in its own clone: three phases, one failed review and its repair, one failed test and its repair, the milestone pause, the refusal to go on without a sign-off, the landing. Each session gets exactly the prompt file the driver wrote for it |
| Records | Every call has a start and an end and its session file. Before and after the attempt its record matches the reference; both machines have the common settings, and CCT's own hooks are still there; a second machine of the same arm, installed at another time, matches too. Other permissions, another model or effort in the settings files, another skill file and another default model in the environment are told apart. The driver's file has the decided values. Another reviewer's profile, named by a variable, is told apart. **The guard's record without its last session is rejected, because that session's file is there. So are a session that was taken up again past the guard, found by the lines it wrote when it comes within a second of a recorded launch, and one of which only a subagent's file is left. An arm with its sandbox switched on is told apart** |
| `plain-plan` | A first session in `acceptEdits` is refused; in plan it starts. The session cannot be taken up again to build while it ended in plan and no approval is on record. Taken up again in plan, it shows its plan; `send-plan` sends it from its file, after a statement the customer approved, and the customer corrects the plan: `approve` takes neither. Shown again in another launch, `approve` refuses the text the ended launch sent; sent again and approved, the approval goes on record, the plan is approved in the dialog (the fake takes a line for the choice) and the session builds in `acceptEdits`. Its record passes; without the approval, or without the sending of the plan, it fails |
| A session taken up again | In a terminal, through the guard: a resume that does not name model, effort and mode is refused, and so is one in another mode than its session ended in. One that names them goes on as decided, and the guard's record of both launches of the session is whole, each held to the lines it added |
| What each launch gets | Model, effort and permission mode, as the guard works them out before the launch, are what arrives: `acceptEdits` for every session that builds, in both arms, and plan mode for every review. Without a run record no model is started. **A lower effort set in the driver's clone alone is refused, the driver parks, and after the setting is removed it builds the phase and lands.** An `ask` rule in the clone alone, the flag `--setting-sources`, another log than the attempt's and a log that cannot be written are each refused too |

What it does not show: `cct-light`, the real plan dialog of `plain-plan`, the shaping commands (the pitch is a ready-made one), anything a
real model decides, and whether the real Claude Code takes model and effort from the settings file.

**`setup_run.py account`** is for the real account, on the machine that will run the attempts. It shows how Claude Code
is logged in (four fields, nothing personal) and judges it with the billing check. Whether usage credits are off is on
a page a person has to look at (claude.ai, Settings, Usage); with `--statement FILE --operator NAME` it asks what they
saw and writes the statement the billing check wants. Claude Code's own stored copy of that switch is shown as a hint,
because it can be old; if it says "on", nothing is cleared. It asks the real `claude`, also when the guard stands first
on the path; if only the guard is there, it says so, and the real one is named with `--claude`.

**Run on the owner's own computer on 2026-12-31.** The login is recognised as a plan's, and the owner saw that
usage credits are switched off. The machine itself was refused, as it should be, because routes that could be
billed were in reach. So an attempt does not run on a computer in daily use,
only on the fresh machine every arm gets. There the operator logs in through the browser with the plan, and the same
command is run again on the day; a statement is good for one day.

**Found on the way:**

- A Claude Code **cloud session cannot run an attempt.** There `claude auth status` says `oauth_token` and names no
  plan, also with an empty home directory, so the billing check refuses it, as it should.
- The driver books every review of a command-line reviewer at a flat 2 US dollars: [open point 19](#open-points-for-the-owner).

## Every point where CCT waits for a person

| # | Where | `cct-light` | `cct-robust` | Form of the stop | Source |
|---|---|---|---|---|---|
| 1 | Open decisions of a pitch | no | yes | Choice dialog (`AskUserQuestion`) in the main session, the agent's default first | `shape.md:23-25` |
| 2 | Cycle number at `/bet` | no | yes | Question in the chat | `bet.md:21` |
| 3 | Open decisions of the plan | yes | yes | Choice dialog in the main session | `spec-workflow/SKILL.md:78-79` |
| 4 | Approval of `plan.md` and `spec.md` | yes | yes | The session asks in the chat. The gates read `status: approved` in the frontmatter of `plan.md` | `spec-workflow/SKILL.md:80-81`; `docs/spec-driven-development.md:17` |
| 5 | Approval of `tasks.md` | no (`lightweight` has none) | only if the build agent wrote it | Question in the chat | `build.md:17`, `:104` |
| 6 | Origin check at exit 2 or 3 | yes | yes | Choice dialog with exactly A, B, C | `origin-check.md:52-77` |
| 7 | Delegation plan | yes | no (the driver runs one session for each phase) | Shown in the chat before executing | `build.md:37` |
| 8 | "Run code-simplifier?" | yes | no | Question in the chat | `build.md:83` |
| 9 | Commit and push | yes | in the planning session only | The hook blocks `git commit`; the agent asks; after "yes" it writes a one-time approval file and retries | `protect-git.sh:5-21` |
| 10 | Manual testing, "is the phase complete?" | yes | deferred to the milestone | Question in the chat | `phase-workflow/SKILL.md:70-76`, `:123-127` |
| 11 | Values of `automation.json` | no | yes | The session shows the JSON before it writes it | `auto-build.md:26-45` |
| 12 | Milestone pause | no | yes, after every second phase | Driver exit 3. A line `approved-by: <name> <date>` under the checkpoint in `automation-summary.md`, then `--resume` | `auto-build-loop/SKILL.md:211-218`, `:277-279` |
| 13 | Review breaker: 5 rounds, 900 seconds, the same findings twice, or no provider | no | yes | Driver exit 4. `/review-decide approve`, `reject` or `retry`, run by a person in a session, then `--resume` | `shared/skills/review-loop/SKILL.md:84-89`; `review-decide.md:6-17` |
| 14 | Any other park | no | yes | Driver exit 4 and an escalation file. A person repairs and commits, then `--resume` | `auto-build-loop/SKILL.md:248-263` |

In `cct-light` no stop is a file edit by a person and none needs a label. In `cct-robust` two stops are outside any
session, so the operator must act by hand: the `approved-by:` line and `/review-decide`. The `reviewed` label of CCT
belongs to the profile `merge` and to GitHub (`shared/skills/auto-build-loop/SKILL.md:56-61`). It is not used here.

## What the second model needs, and what it costs

| Reviewer | Type | Needs | Model reported? | Cost | Source |
|---|---|---|---|---|---|
| A hosted OpenAI-compatible API. CCT's verified example is DeepSeek | `openai-compatible` | An entry with `base_url`, `api_key_env`, `model`, `disable_thinking = true`, the two price keys; the key in an environment variable, for example `DEEPSEEK_API_KEY` | Yes | Measured from token counts when both price keys are set. One round measured 0.004 to 0.006 US dollars in September 2026 | `docs/auto-code-review-setup.md:36`, `:53-69`, `:221-227` |
| A local model behind vLLM | `openai-compatible` | A served model and its address. No key | Yes | No bill. The ledger debits 2 US dollars an invocation as an estimate | `docs/auto-code-review-setup.md:37`, `:91-102`, `:228-230` |
| Codex CLI | `cli` | The `codex` CLI installed and logged in | No: it counts as unverified, so the review is refused unless the owner writes `review.allow_same_model` | Not measured; the estimate applies | `shared/templates/provider-profile-template.toml:84-89`; `docs/auto-build.md:175-183` |
| Claude Code headless | `cli` | Nothing more than the builder has | Yes, from the JSON result. It must be another model than the builder's | Claude Code's own price | `shared/templates/provider-profile-template.toml:91-107` |

Setting one up is an entry in `~/.cct/providers.toml`, an exported key, `providers-health.sh --provider <name>` and
one probe (`docs/auto-code-review-setup.md:271-280`). The work is minutes. The money for the probe is one small call.

One contradiction in the repository: the provider template says every provider still needs a `command` line because
"type-aware dispatch" is not wired (`shared/templates/provider-profile-template.toml:9-13`). The cookbook shows a
working DeepSeek entry without one (`docs/auto-code-review-setup.md:53-69`). The probe settles it. Open point 7.

## Where each CCT setting comes from

| Setting | File and line |
|---|---|
| Install command `./scripts/setup.sh --claude-code` | `README.md:47`; `docs/install.md:14` |
| What the install writes, and where | `adapters/claude-code/setup.sh:4-14`; `docs/install.md:50`, `:58-61`; `docs/configuration-layers.md:15-58` |
| The four always-loaded rules | `adapters/claude-code/setup.sh:26` |
| The global `CLAUDE.md` a fresh install writes | `adapters/claude-code/setup.sh:720-783` |
| Hooks that are wired, `HOOK_STOP_BLOCK=false` | `adapters/claude-code/.claude/settings.json:6-12`, `:13-128` |
| `cct start`, `--peer-review`, `--peer-review-off` | `scripts/cct:36-42`; `adapters/claude-code/claude-code:608-609`; `docs/auto-code-review-setup.md:169-177` |
| Other flags go through to `claude` | `adapters/claude-code/claude-code:640`, `:2357-2358` |
| Four phases and their agents | `README.md:163-171` |
| Models and efforts of the phase agents (research, plan, review: `opus`, `high`; build: `sonnet`, `medium`) | `adapters/claude-code/.claude/agents/research.md:5-6`, `plan.md:5-6`, `review.md:5-6`, `build.md:5-6` |
| `spec_mode` values and what each requires | `docs/spec-driven-development.md:11-15`; `shared/skills/spec-workflow/SKILL.md:14-44` |
| Which changes get `full` | `shared/skills/spec-workflow/SKILL.md:16`, `:20`; `docs/developer-cookbook.md:282-288` |
| Plan approval gate, `status: approved` | `shared/skills/spec-workflow/SKILL.md:75-86`; `docs/developer-cookbook.md:68-69`; `scripts/auto-build-loop.sh:1410` |
| Open decisions are asked by the main session | `shared/skills/spec-workflow/SKILL.md:78-79`; `adapters/claude-code/.claude/agents/plan.md:23` |
| Steps after a phase: tests of the build, manual testing, commit gate, wait for approval | `shared/skills/phase-workflow/SKILL.md:46-80` |
| "A new session after each phase" | `shared/skills/phase-workflow/SKILL.md:165-167`; `shared/skills/agent-team-protocol/SKILL.md:87` |
| Collaboration modes `single` and `dual` | `docs/peer-review.md:201-206` |
| Shape-Up for product-shaped work; `/shape`, `/bet`, `/cycle-start` | `docs/shape-up-workflow.md:20-24`, `:85-116`, `:186-192` |
| `/auto-build <feature-id> [profile]` | `adapters/claude-code/.claude/commands/auto-build.md:3`, `:26-45`, `:55-59` |
| Driver command line and exit codes | `shared/skills/auto-build-loop/SKILL.md:106-112`; `scripts/cct:53-54` |
| `cct build` runs in its own clone | `docs/auto-build.md:7-12`; `adapters/claude-code/claude-code:2501`; `scripts/auto-build-isolated.sh:86`, `:104` |
| What the driver checks before it starts | `shared/skills/auto-build-loop/SKILL.md:134-138`; `scripts/auto-build-loop.sh:1330`, `:1381-1386`, `:1410-1418`, `:1571-1591` |
| Profiles and what each may publish | `shared/skills/auto-build-loop/SKILL.md:17-24`; `README.md:139-144` |
| Default caps: 8 phases, 5 review rounds, 3 fix sessions, 4 hours, 25 US dollars | `shared/skills/auto-build-loop/SKILL.md:331-332`; `shared/templates/sdd/automation-template.json:9-42` |
| Milestone pause and its sign-off | `shared/skills/auto-build-loop/SKILL.md:211-218`, `:277-279` |
| Review breakers and `/review-decide` | `shared/skills/review-loop/SKILL.md:84-89`; `adapters/claude-code/.claude/commands/review-decide.md:6-17` |
| Reviewer must be another, reported model | `docs/auto-build.md:165-203`; `docs/configuration-reference.md:84-85` |
| Reviewer set-up, probe, cost, diff limit | `docs/auto-code-review-setup.md:44-69`, `:143-162`, `:219-232`, `:234-253` |
| Ledger and what is in it | `shared/skills/auto-build-loop/SKILL.md:222-235`; `docs/auto-build.md:51-55` |
| Where Claude Code transcripts are read from | `scripts/lib/review-verdict.sh:143-146`; `docs/configuration-reference.md:229` |
| Subagent outputs | `adapters/claude-code/docs/agent-traces.md:5-16` |
| Gate scripts read `CCT_SPECS_DIR` | `scripts/validate-spec.sh:22-24`; `scripts/check-origin-alignment.sh:33-35`; `scripts/auto-build-loop.sh:114` |

## Open points for the owner

Each is a question the repository does not answer, with a recommended answer.

1. **Decided by the owner on 2027-01-01: `claude-sonnet-5-6` at `medium`** for the main session of all four arms and for the robust
   driver's headless build and fix sessions. That is the effort of CCT's shipped build agent, and it gives the plain
   arms a comparable builder. CCT's phase agents keep the models and efforts their files name (research, plan and
   review: `opus`, `high`; build: `sonnet`, `medium`). The rehearsal showed that the settings file is in reach
   of the driver's sessions. Open until the first call the owner approves: that Claude Code follows its keys.
   First the owner chose `claude-sonnet-5`. That did not fit the other decision, that CCT is tested as shipped: its build
   agent names the alias `sonnet`, which means Sonnet 5.6 today. With Sonnet 5.6 as the builder both hold.
   The effort stands under `modelSettings`, because newer models ignore the plain key `effortLevel` in the user's file.
   A smaller side model can answer in every arm: Claude Code reads web pages with a helper on the alias `haiku`. It is
   pinned, and `run_manifest.py models` expects it and nothing else beside the named models.
2. **How long may `ask-customer` wait?** The command is built ([`tools/ask-customer`](tools/ask-customer)). It waits
   100 seconds, then says the customer has not answered yet and how to go on waiting. Claude Code stops a shell command
   after two minutes unless the session asks for more, up to ten
   ([tools reference](https://code.claude.com/docs/en/tools-reference)).
   *Recommended:* keep the 100 seconds. They are inside the limit without the session having to do anything.
3. **The same permissions in every arm, and which mode.** CCT's `balanced` tier is the only documented set that never
   prompts. Its mode `dontAsk` has a price: in it **Claude Code denies `AskUserQuestion`, also if a rule allows it**
   ([permission modes](https://code.claude.com/docs/en/permission-modes)). CCT's commands and agents ask their open decisions
   and the origin check with exactly that tool, so the CCT arms would lose their dialogs.
   The owner first accepted the mode `default` for every arm, with the merge of PR 693. But CCT's driver starts its
   sessions with `--permission-mode acceptEdits` (`scripts/auto-build-loop.sh:4854`), and a flag goes before the settings.
   *Now:* the tier's `allow` and `deny` lists with the mode `acceptEdits`, in every arm. The modes are the same and CCT's
   driver stays as shipped. Dialogs still reach the customer. Against `default` the mode adds little here: it
   approves edits and common file commands in the working folder, which the allowed tools `Edit`, `Write` and `Bash`
   approve too. Every prompt is answered no (G9). Auto mode is switched off, because it would add a checking model of
   its own. The report says that CCT was not run in the mode its tier ships with.
   **Decided by the owner on 2027-01-01:** `acceptEdits` for every build and fix session in all four arms; `plain-plan`
   starts in `plan` and changes to `acceptEdits` when its plan is approved; the independent reviewer stays in `plan`.
4. **Decided by the owner: this is "light".** It was chosen because it has the shape of `plain-plan`: one session,
   one approved plan, then the build. It forces `lightweight` although CCT's rule gives this product `full`, and it
   runs all phases in one session although CCT says not to. The report prints both. The owner's second choice was the
   Ralph Loop (`shared/skills/ralph-loop/SKILL.md`).
5. **The installer's questions.** `setup.sh` asks yes/no questions (jq, the session backend, the copyright company).
   *Recommended:* install `jq` beforehand and run the installer without a terminal, so that it answers "n" itself.
6. **Who writes `status: approved`?** The repository says the user approves and the gates read the field. It does not
   say who edits the file.
   *Recommended:* the session writes it after the customer's answer. The operator never edits `plan.md`.
7. **Decided by the owner: another Claude model, run through Claude Code** (`type = "cli"`, the last row of the
   table of reviewers). Nothing is billed; the monthly Anthropic credits are used. **The model is
   `claude-opus-5-6`:** another one than the builder's, as CCT requires. Proven with the probe before the pilot.
   What follows for reading the results: CCT's own research, plan and review agents run on `opus` too, so the tokens
   by model do not show what the reviews used; the kinds of work do (point 12). And because the alias `opus` is pinned to
   the same id, `run_manifest.py models` cannot tell that the reviewer was silent. That is seen in the guard's record
   and in `findings-round-N.json`.
8. **Profile `advisory` or `unattended`?** `unattended` adds the coverage contract and admission, and needs a
   finalized `verification.yaml` written by a person.
   *Recommended:* `advisory`. Say in the report that CCT's strictest profile was not tested.
9. **The first prompt of `cct-robust`.** `/shape` takes a one-line topic; the request has three paragraphs.
   *Recommended:* the form above. *Otherwise:* skip Shape-Up and start with the plan agent, which removes `/bet`,
   `/cycle-start` and the hill chart and leaves "full spec, driver, reviewer".
10. **Who writes `tasks.md` for a driver run?** The agents' files give it to the build agent; the driver needs it first.
    *Recommended:* the fixed text T1 asks the plan agent for it. The owner confirms that this is how it is done.
11. **The values of `automation.json` that differ from the template**: `caps.cost_usd` 200, `caps.wall_clock_sec`
    28800, `phases.max_phases` 30, `review.diff_max_lines` 4000.
    *Recommended:* as in the table. With the defaults the run would stop at 25 US dollars or at the eighth phase.
12. **Which steps are "checking"?** The effort tool marks a whole session file as a review (`--role review`), and in
    both CCT arms the review has a file of its own. In `cct-robust` this follows from point 7: the reviewer is a Claude
    Code session, and the guard's start line names it by the reviewer's model and the session id, as the rehearsal
    shows. In `cct-light` the review is a subagent. Claude Code 2.1.358 writes a subagent's steps to
    `<session id>/subagents/agent-<id>.jsonl`, with the agent's name as `agentType` in the `.meta.json` file beside it;
    this was seen in session files of a cloud session, not yet with CCT's `review` agent.
    *Recommended:* the rule as [effort-record.md](effort-record.md) now has it: these files are "checking", whole.
    Still to be settled with the hand-sorted sample: while a subagent works, the main session's waiting is timed too,
    and gets the kind of its next step.
13. **The customer and `/review-decide`.** The customer is not an engineer and will answer "You decide."
    *Recommended:* the rule of [stand-in.md](stand-in.md). First breaker of a phase: `retry`. Second breaker of the
    same phase: `approve`, recorded as an override and never as a review that passed, and
    the phase is shown in the report as accepted on a bypass.
14. **Decided: the milestone sign-off follows the stand-in's trial.** The owner's stand-in tries the product at the
    checkpoint. The operator signs only after a trial that passed, or as an override after two holds, and writes
    which of the two into the sign-off line (step 13 of the script).
15. **The gate scripts in a product's repository.** The installed commands and skills call
    `scripts/validate-spec.sh` and `scripts/check-origin-alignment.sh` by a path inside the project
    (`adapters/claude-code/.claude/commands/auto-build.md:18-19`, `commands/phase-complete.md:17`,
    `shared/skills/agent-team-protocol/SKILL.md:46`). An empty product repository has no `scripts/`. Only the driver
    points them at another project (`scripts/auto-build-loop.sh:114`). A second thing of the same kind: the manifest
    with the origin rule and the plan-mode rule (`adapters/claude-code/.claude/CLAUDE.md:23-36`, `:50-52`) is not the
    text a fresh install writes (`adapters/claude-code/setup.sh:723-783`), and no line of the installer was found that
    copies it.
    *Recommended:* the owner says how a session in another project is meant to reach them. Until then: export
    `CCT_REPO_DIR=<checkout>` and `CCT_SPECS_DIR=<project>/specs` in both CCT arms, and record what the session did
    when the path was missing.
16. **The cost of an interactive session.** `claude --help` offers `--max-budget-usd` only with `--print`.
    *Recommended:* the operator's watch adds up the usage in the session files with one price table for all arms. The
    table must hold the chosen model; CCT's own lists three (`docs/configuration-reference.md:184-201`).
17. **Interactive or headless for the plain arms.** `plain` could run with `claude -p`; `plain-plan` cannot, because
    its plan needs an approval in the terminal.
    *Recommended:* all sessions interactive, in one recorded terminal, so that the two plain arms differ in plan mode
    only.
18. **Settled from the Claude Code documentation on 2027-01-01:** the choices after a plan and the mode they lead to
    (`plain-plan`, step 5); `ask-customer` while planning (the same section); the settings key for the default model;
    the time limit of one shell command (point 2); how to start without MCP servers and connectors (the table of what is
    the same in every arm). Seen for real in the first call the owner approves.
19. **The driver's cost ceiling counts reviews too high.** CCT does not read what a command-line reviewer cost. It
    books 2 US dollars for every review as an estimate (`scripts/auto-build-loop.sh:1275`;
    `docs/auto-code-review-setup.md:228-230`), and the estimate counts against `caps.cost_usd`. In the rehearsal four
    reviews that cost nothing were booked as 8 dollars. A long build with many review rounds could stop at the
    ceiling of 200 although it used much less.
    *Recommended:* keep the driver's own figure out of the report, take the cost from the session files, and set
    `unattended.budget.estimate_usd_per_invocation` before the freeze to a figure based on the first real review the
    owner approves (the reviewer's probe, set-up step 8).
20. **Decided by the owner: the reviewer runs at `high`,** the effort of CCT's shipped review agent. Its command names
    it, because without one it would run at a level nobody chose. The documentation says that the flag goes before the
    settings. The run record declares the effort and the guard records it for every call.
