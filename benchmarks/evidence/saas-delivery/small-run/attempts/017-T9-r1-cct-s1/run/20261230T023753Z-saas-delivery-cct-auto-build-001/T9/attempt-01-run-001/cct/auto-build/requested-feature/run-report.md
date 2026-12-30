## Run report

Rendered from the run ledger `.cct/auto-build/requested-feature/`.

### Outcome

- Outcome: landed (status: done)
- Profile: advisory; branch: `feature/requested-feature`
- Pull request: none

### Phases

| Phase | Status | Review | Fix sessions | Cost | Elapsed |
|---|---|---|---|---|---|
| 1. US1: A program downloads all my items as one file | done | PASS, 2 round(s) | 0 | $0.8827 | 3m |
| 2. US2: A very large export, also to a slow client | done | PASS, 3 round(s) | 0 | $1.1758 | 6m |

Elapsed time includes time spent stopped.

### Cost

- Total: $2.0585 of a $10.9400 cap
- Metered: $2.0585; estimated: $0.0000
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
- `collaboration/build-review.md` in the spec directory
- On the machine that ran it, in `.cct/auto-build/requested-feature/`: `state.json`, `events.jsonl`, `phases.tsv`, `phase-1`, `phase-2`
