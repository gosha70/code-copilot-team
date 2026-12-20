---
description: "Update a scope's status on the hill chart of the active pitch."
argument-hint: "<scope> <up|down|done|cut> [--force]"
---

Update a scope's status on the hill chart of the active pitch.

Usage: `/hill <scope> <up|down|done|cut> [--force]`

## Steps

### 1. Parse arguments

- `<scope>` — scope id (`S1`, `S2`, ...) as it appears in `pitch.md` and `hill.json`.
- `<up|down|done|cut>` — target status. Maps to `uphill`, `downhill`, `done`, `cut`. `cut` is the owner's cut of the scope (a circuit-breaker cut or a scope drop); only the owner runs it, never a build session on its own reading of a cut's trigger.
- `--force` (optional) — required to move a scope from `done` back to `uphill` (treats the work as not-actually-done), and to move a `cut` scope back to any other status (reinstates the scope).

### 2. Find the active pitch

Scan `specs/pitches/*/pitch.md` for `bet_status: building`.

- 0 matches → refuse with: "No active cycle. Run `/cycle-start <pitch-id>` first."
- >1 match → refuse with: "More than one pitch is building (\<list\>). Resolve before running `/hill`."
- exactly 1 → that's the active pitch.

### 3. Verify scope and load hill.json

Read `specs/pitches/<active-pitch>/hill.json`. The named scope must exist. Refuse otherwise (likely a typo or the pitch was changed without re-running `/cycle-start`).

### 4. Validate the transition

| Current → Target | Allowed |
|------------------|---------|
| uphill → downhill | yes |
| uphill → done | yes (skipping downhill is unusual but legal) |
| downhill → done | yes |
| downhill → uphill | yes (you discovered an unknown) |
| done → downhill | yes (work was prematurely declared done) |
| done → uphill | requires `--force` |
| uphill, downhill or done → cut | yes (the owner's cut; put the cut and its date in the note) |
| cut → uphill, downhill or done | requires `--force` (the scope is reinstated) |

### 5. Update hill.json

- Set the scope's `status` to the target.
- Set the scope's `last_updated` to ISO-8601 now.
- For `cut`, set the scope's `note` to the cut and its date (e.g. `owner: cut 2, 2026-12-16`).
- Set the file root `updated_at` to ISO-8601 now.

### 6. Report

Print:
- Pitch id, scope id and name
- Transition (e.g. `uphill → downhill`)
- Current state of all scopes (one-line summary like `S1=done S2=downhill S3=uphill`)
- If every scope is `done` or `cut`: "All scopes complete. Run `/cooldown` to close the cycle."

In a driver-built cycle (`cct build <pitch-id>`), the auto-build driver moves a scope to `downhill` when a phase naming it starts and to `done` when the last phase naming it lands through the driver's review, verifier and coverage gates; `/hill` remains the manual path for session-driven cycles and for corrections. The driver never moves a `cut` scope, and never marks a scope `done` for a phase its task check stopped or flagged (a phase that left files its task rows name unchanged); set those with `/hill`. To cut tasks of a phase rather than a whole scope, the owner writes a `<!-- cut: tasks N,M (owner, YYYY-MM-DD) -->` line in the feature's `tasks.md` (see `docs/auto-build.md`, "A Phase That Skips Its Tasks").
