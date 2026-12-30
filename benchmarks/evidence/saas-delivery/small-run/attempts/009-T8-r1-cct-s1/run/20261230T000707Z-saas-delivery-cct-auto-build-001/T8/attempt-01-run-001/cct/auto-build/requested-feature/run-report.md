## Run report

Rendered from the run ledger `.cct/auto-build/requested-feature/`.

### Outcome

- Outcome: landed (status: done)
- Profile: advisory; branch: `feature/requested-feature`
- Pull request: none

### Phases

| Phase | Status | Review | Fix sessions | Cost | Elapsed |
|---|---|---|---|---|---|
| 1. US1: Settings of the lock | done | PASS, 1 round(s) | 0 | $0.3602 | 2m |
| 2. US2: Lock and end of the lock | done | PASS, 1 round(s) | 0 | $0.6168 | 3m |
| 3. US3: Password recovery and running sessions stay as they are | done | PASS, 2 round(s) | 0 | $1.0407 | 5m |

Elapsed time includes time spent stopped.

### Cost

- Total: $2.0177 of a $11.3000 cap
- Metered: $2.0177; estimated: $0.0000
- Outside phases (probe, landing gates): $0.0000

### Verification

No requirement has a verifier in this run.

### Escalations

None.

### Guidance

- Notes still in the inbox, unread: 0

### For a person to do

- Review branch `feature/requested-feature`; this profile opened no pull request

### Evidence

- `collaboration/build-review-phase-1.md` in the spec directory
- `collaboration/build-review-phase-2.md` in the spec directory
- `collaboration/build-review-phase-3.md` in the spec directory
- `collaboration/build-review.md` in the spec directory
- On the machine that ran it, in `.cct/auto-build/requested-feature/`: `state.json`, `events.jsonl`, `phases.tsv`, `phase-1`, `phase-2`, `phase-3`
