
### Phase 1 complete — US1: a release map is generated from its sources and checked against them (2026-12-23T05:03:14Z)
Review: PASS (see specs/release-map-generator/collaboration/build-review-phase-1.md).
Tasks: every file the task rows name was changed.

### Phase 2 complete — US2: the check runs where the other drift guards run, and the release steps name it (2026-12-23T05:06:32Z)
Review: PASS (see specs/release-map-generator/collaboration/build-review-phase-2.md).
Tasks: every file the task rows name was changed.

## Run complete (2026-12-23T05:06:54Z)
Profile: advisory — nothing was pushed. Branch: feature/576-release-map-generator.
Review artifacts: specs/release-map-generator/collaboration/.

<!-- run-report:start -->
## Run report

Rendered from the run ledger `.cct/auto-build/release-map-generator/`.

### Outcome

- Outcome: landed (status: done)
- Profile: advisory; branch: `feature/576-release-map-generator`
- Pull request: none

### Phases

| Phase | Status | Review | Fix sessions | Cost | Elapsed |
|---|---|---|---|---|---|
| 1. US1: a release map is generated from its sources and checked against them | done | PASS, 5 round(s) | 0 | $7.1615 | 21m |
| 2. US2: the check runs where the other drift guards run, and the release steps name it | done | PASS, 1 round(s) | 0 | $1.3290 | 3m |

Elapsed time includes time spent stopped.

### Cost

- Total: $8.4905 of a $120.0000 cap
- Metered: $8.4905; estimated: $0.0000
- Outside phases (probe, landing gates): $0.0000

### Verification

No requirement has a verifier in this run.

### Escalations

- esc-1, phase 1: `review_breaker`. Resolved by a person: review breaker retry approved (phase 1).

### For a person to do

- Review branch `feature/576-release-map-generator`; this profile opened no pull request

### Evidence

- [build-review-phase-1.md](collaboration/build-review-phase-1.md)
- [build-review-phase-2.md](collaboration/build-review-phase-2.md)
- [build-review.md](collaboration/build-review.md)
- On the machine that ran it, in `.cct/auto-build/release-map-generator/`: `state.json`, `events.jsonl`, `phases.tsv`, `escalations`, `phase-1`, `phase-2`
<!-- run-report:end -->
