# Records of the small run (SaaS delivery benchmark)

The records behind [the report](../../../../docs/saas-delivery-benchmark.md).
Run on 2026-12-29 and graded on 2026-12-30. `report.md` is the printed report.
This command prints the same text again from the files here. It calls no model
and uses no network:

```bash
PYTHONPATH=scripts:. python3 -m benchmarks.adapters.saas_delivery report benchmarks/evidence/saas-delivery/small-run
```

| File | What it is |
|---|---|
| `manifest.json` | What was fixed before the run. It was merged before the first attempt, and every attempt carries its hash |
| `stage-log.jsonl` | Start, the planned pause, the owner's word to go on, the end |
| `attempts/<attempt>/arm-record.json` | What the arm loaded, and the isolation probe before and after |
| `.../prompt.md` | The brief as the agent got it: the task's brief and one closing sentence |
| `.../run-record.json` | How it ended; time, tokens and the tool's cost estimate per session |
| `.../acceptance.json` | The grading: every hidden check with its three results, by identifier and category |
| `.../visible-tests.json` | The project's own tests on the saved trees |
| `.../diff.patch` | Everything the attempt changed |
| `.../cct/` | `cct` only: the driver's ledger, with the reviews and the answers to them |
| `false-start/` | An earlier start with an invalid key: three attempts, no answer from the builder's model |

The [blind defect hunt](../defect-hunt/result.md) attacked the versions in these
`diff.patch` files after the run.

## What was left out, and what was changed

- **Transcripts** of the sessions, and the saved trees. The trees are the
  starting project with `diff.patch` applied.
- **`build-result-*.json` and `fix-result-*.json`** of the ledger are
  transcripts too. A file with a note stands in for each, because the report
  counts the files.
- **The application's log** in `acceptance.json`: it shows what the checks did.
  A note stands in its place.
- **The driver's prompts and test logs.**
- In `diff.patch` the paths on the operator's computer are now `a/` and `b/`.

Nothing else was changed. The hidden checks, the reference solutions and the
wrong solutions are still sealed. Their hashes are in
[`commitments.md`](../../../../specs/saas-delivery-benchmark/commitments.md).
