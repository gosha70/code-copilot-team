# The effort record: how work is sorted into kinds

The [report](report-template.md) shows where each attempt's effort went. The sorting is done by fixed rules from the
recorded sessions, the same for every arm, so that nobody decides afterwards what a session "really" was.
[`tools/effort_ledger.py`](tools/effort_ledger.py) applies them to a Claude Code session file.

## The unit

A **step** is one action of the agent: a tool call, or a message without one. Its time runs from the moment it is
recorded to the next recorded event. Its tokens are the output tokens of the message that holds it. A message with
several tool calls shares its time and tokens equally among them.

## The kinds, by the first rule that fits

| # | A step is | When |
|---|---|---|
| 1 | **A person** | The time between an `ask-customer` call and its answer, and the time from a message with which the agent stopped to the next message of a person. A person's minutes, counted apart from the agent's |
| 2 | **Understanding** | The `ask-customer` call itself |
| 3 | **Checking** | Any step of a session that the arm runs as a review, with another model or the same one. A review session is one the driver records with the role `review`, or one started by a review command |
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
- **A person's time away from the keyboard.** Only the wait for an answer is recorded, and the operator's notes.

The record says how the effort was spread. It does not say whether it was well spent.
