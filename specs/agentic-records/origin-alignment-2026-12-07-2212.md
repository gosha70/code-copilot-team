# Origin alignment check — agentic-records

Date: 2026-12-07 22:12 EST. Gate: plan approval, before the unattended run.
Checked by the orchestrating session, which read issue #583 in full
(`gh issue view 583`, no comments) and the owner's instruction in this
session; both are saved under `origin/`.

Origin: gosha70/code-copilot-team#583
(`specs/agentic-records/origin/2026-12-07-issue-583.md`), and
`specs/agentic-records/origin/2026-12-07-owner-auto-build-instruction.md`.

Origin claim:
> "Extract a small, versioned, installable contract package,
> agentic-records (import agentic_records). It has no third-party
> dependencies. Session Analytics becomes its first consumer, and any
> other analyzer can depend on it without taking the store, the judge or
> the Studio. It defines records, protocols and rules. It does not define
> storage" (issue #583). The owner: "try to build this without a human
> in-the-loop ... You are allowed to create a worktree, commit, and push,
> BUT NOT MERGE".

Working claim:
> `spec.md` delivers `packages/agentic-records/` (standard library only,
> `CONTRACT_VERSION` 0.1.0, the issue's records and protocols by
> reference, registry with four entry-point groups, vocabularies as data,
> JSON Schemas, `compat.py`, `testing.py`) and moves Session Analytics
> onto it in ten phases of one unattended run and one pull request:
> adapters become `RecordSource`s with `Capabilities`; lineage detection
> is gated on `turn_identity`; steps, runs, expectations, observations,
> feedback on any entity and evaluations get store tables; the auto-build
> ledger and the benchmark records become sources; three evaluators, the
> default projector, an OCEL 2.0 JSON sink and a `kiro-stream-json`
> source ship; both reported defects get a regression test.

## Coverage

| The issue | Requirement |
|---|---|
| Gap: no `Run` above sessions; expectations tied to the auto-build ledger | FR-16, FR-18 |
| Gap: no place for observations made after a run | FR-16, FR-17 |
| Gap: a record is still a turn list | FR-13 |
| Gap: one capability per source | FR-11 |
| Gap: tool results carry no exit status, start time or duration | FR-14 |
| Gap: feedback targets a session, a turn or a tool call only | FR-20 |
| Gap: no evaluation result other tools can read | FR-21 to FR-24 |
| Gap: nothing produces an event log | FR-25, FR-26 |
| Gap: not installable | FR-1 |
| Gap: adapters register only by editing `_register.py` | FR-9, FR-10 |
| Defect 1: every source parsed as a Claude Code transcript | FR-12 |
| Defect 2: tool calls without an exit status get no result row | FR-14, FR-28 |
| Package layout, records, protocols, registration | FR-1 to FR-10 |
| Rules 1 to 8 | FR-3 (1), FR-22 (2, 8), FR-25 to FR-27 (3), FR-18, FR-19, FR-27 (4), FR-11, FR-12 (5), FR-6, FR-25 (6), FR-15 (7) |
| Versioning | FR-2 |
| Transition table, all eight rows | FR-7, FR-11, FR-16 to FR-21 |
| First sources (Claude Code, Aider, Pi, auto-build, benchmark, kiro-stream-json) | FR-7, FR-8, FR-18, FR-19, FR-27 |
| First evaluators and the default projector | FR-23, FR-25 |
| Slices 1 to 7 | phases 1 to 10 in `tasks.md` |

Mismatches:
  - `LogEvent.ts` is `Optional[str]`, where the draft writes `str`. The
    draft's own rule 3 forbids a fabricated timestamp, and an order-only
    step has none. Everything else in the draft is checked field for field
    by `verify/fr_check.py FR-3`, computed from the issue's code block.
  - "The package is tagged and released on its own
    (`agentic-records-v0.1.0`)" is not done by this run. The owner allowed
    commit and push and forbade merge; a tag on an unmerged branch would
    release unreviewed code. The package carries the version and the
    schemas carry the same one; cutting the tag stays with the owner.
  - `benchmark_result` is kept as a projection written beside the
    benchmark `Run`, where the transition table reads as a replacement.
    The runs and observations are stored as the table says; removing the
    projection would change an export format and five readers for no
    gain the issue names.
  - Rule 8 is enforced for every contract evaluator. The existing judge
    KPIs are not contract evaluators and are left as they are: a Claude
    Code transcript does not say who drove it, so gating them on `driver`
    would empty them. The package README and the CHANGELOG say so.
  - `heuristic_label` and `session_analysis` become readable as
    `Evaluation(kind="judge")` through a view; their tables do not change.
  - The Kiro source follows the one recorded capture (`kiro-cli 3.8.1`),
    whose tool kinds (`read`, `execute`, `edit`) differ from the names the
    issue's prototype reported (`shell`, `write`, `read`, `grep`, `glob`).
    The prototype's event files are not available to this repository.

None of these removes a capability the issue asks for.

Verdict: aligned
Confidence: high
