# The effort record: how work is sorted into kinds

The [report](report-template.md) shows where each attempt's effort went. The sorting is done by fixed rules from the
recorded sessions, the same for every arm, so that nobody decides afterwards what a session "really" was.
[`tools/effort_ledger.py`](tools/effort_ledger.py) applies them to a Claude Code session file.

## The unit

A **step** is one action of the agent: a tool call, or a message without one. Its time runs from the moment it is
recorded to the next recorded event. Its tokens are all the tokens billed for the model's answer that holds it, kept
apart as written, read, written to the cache and read from the cache, because their prices differ. One answer is
counted once, also when the session file spreads it over several entries, and its usage is taken from whichever of
them carries it. Waits for a person that overlap are counted once. An answer with several tool calls shares its
time and tokens equally among them, and its time runs to the model's next answer. The result is the same however
the session file splits an answer into entries. Money per kind is these four counts times one price table, the same for all arms.

## The kinds, by the first rule that fits

| # | A step is | When |
|---|---|---|
| 1 | **A person** | The time between an `ask-customer` call and its answer, and the time from a message with which the agent stopped to the next message of a person. This is the time of [the owner's stand-in](stand-in.md) or of the operator, counted apart from the agent's. The stand-in's own tokens come from its own session file |
| 2 | **Understanding** | The `ask-customer` call itself |
| 3 | **Checking** | Any step of a session that the arm runs as a review, with another model or the same one. A review session is one whose call the guard recorded with the reviewer's model (`cct-robust`), or the session file of a subagent named `review` (`cct-light`) |
| 4 | **Repairing** | A change to product code or tests while the session is "red": after a test command failed or a review finding was read, until a test command passes |
| 5 | **Testing** | A test command; a change to a test file |
| 6 | **Hand-over** | A change to `README*`, to a file whose name starts with `DEPLOY` or `INSTALL`, or under a `deploy` directory |
| 7 | **Deciding** | A change to any other document (`.md`, `.rst`, `.txt`, `.adoc`), or to a file under `specs/`, `.cct/` or `docs/` |
| 8 | **Building** | A change to any other file; a command that is not a test command |
| 9 | *carried forward* | Reading, searching and messages without a tool call get the kind of the next step that has one of the kinds above. A session's last such steps are **hand-over** |

A **test file** has `test`, `tests`, `spec` or `__tests__` as a directory in its path, or a name like `test_*`,
`*_test.*`, `*.test.*` or `*.spec.*`. A **test command** runs one of the usual runners (`pytest`, `npm test`,
`vitest`, `jest`, `playwright`, `go test`, `cargo test`, `mvn test`, `gradle test`, `dotnet test`, `rspec`,
`phpunit`, `make test`). The list is fixed at the freeze; a runner an arm used that is not on it is added for every
arm, and that is said in the report.

## What the rules cannot see

- **Thinking that changes nothing.** A plan written and then ignored is "deciding" like one that was followed. Section
  3 of the report, "what the effort bought", is there for that: it asks when each checklist item became true.
- **Work inside one long step.** A command that builds and tests is one kind.
- **Steps that run at the same moment.** Subagents and parallel calls are each timed by their own record, so the kinds
  of one attempt can add up to more than its hours on the clock. The report gives the clock hours beside them.
- **Which session is a review.** In `cct-robust` the second model is another Claude model called through Claude Code,
  so every review is a session with a file of its own, with tokens and times like any other. CCT's own record of a
  review round holds neither. [`tools/claude-guard`](tools/claude-guard) writes a line before each call starts, with a call id, the session id
  and what called it, and a line when it ends or is killed. That is how a session is known to be a review, and how
  a call that never ended is still on record. This has not been tried on a real run.
- **A person's time away from the keyboard.** Only the wait for an answer is recorded, and the operator's notes.

The record says how the effort was spread. It does not say whether it was well spent.
