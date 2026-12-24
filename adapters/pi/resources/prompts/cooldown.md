---
description: "Close out a cycle — invoke `cooldown-report` and finalize the active pitch's bet status."
---

Close out a cycle — invoke `cooldown-report` and finalize the active pitch's bet status.

Usage: `/cooldown`

## Steps

### 1. Find the active pitch

Scan `specs/pitches/*/pitch.md` for `bet_status: building`.

- 0 matches → no cycle to close. Continue to step 2 with `active_pitch_id=""`.
- >1 match → refuse. Resolve first.
- exactly 1 → that's the active pitch.

### 2. Determine the cycle number

- If an active pitch was found in step 1: read its `cycle:` frontmatter (e.g. `01`). This is the cycle being closed.
- If no active pitch: list `specs/retros/cycle-NN.md` files and pick the highest `NN`. That's the most recent closed cycle; cooldown reports against it. Confirm with the user before proceeding. If `specs/retros/` is empty or does not exist, refuse — there is no cycle to report on.

### 3. Decide the bet outcome

If no active pitch was found in step 1, skip steps 3–5 and jump to step 6 (cooldown-report only — no frontmatter to mutate).

Otherwise read `hill.json` for the active pitch. Set the `cut` scopes aside first: a `cut` scope is cut by decision, the owner's, and is never counted as unfinished. Judge the outcome on the scopes that remain:

- Every remaining scope is `done` (at least one) → suggest `shipped` (name the cut scopes in the bet log line).
- Some remaining scopes are `done`, some still `uphill` or `downhill` → suggest `shipped` (partial) or `shelved`. Ask the user. Name only the `uphill` and `downhill` scopes as unfinished; name the cut scopes apart, as cut by decision.
- No scope is `done`, also when every scope is `cut` → suggest `shelved`. Ask the user to confirm.

A driver-built cycle arrives here with its scopes already moved by the auto-build driver (phase landed = scope `done`); its automation summary ends with a `Hill chart:` line stating the final state, and a scope no phase named is left where the driver found it. The driver never moves a `cut` scope, and a scope whose phase its task check stopped or flagged stays `downhill` until you set it with `/hill`.

Use AskUserQuestion: "Was the bet `<pitch-id>` shipped or shelved?" — `shipped | shelved`.

### 4. Update pitch frontmatter

- `bet_status:` from `building` → `shipped` or `shelved` per user's choice.

Append to bet log: `| <YYYY-MM-DD> | <shipped|shelved> | Cycle NN closed. <one-line summary of hill final state>. |`

The summary names each `cut` scope as cut by decision, apart from the unfinished ones, with its note when it has one (for example `S1, S2 done; S3 cut by decision`).

### 5. Re-validate

Run `bash ~/.claude/templates/sdd/validate-pitch.sh --pitch-id <pitch-id>`. Refuse if it fails — restore previous state.

### 6. Invoke `cooldown-report`

Use the Agent tool with `subagent_type: cooldown-report`. Pass the cycle number that just finished.

The agent will:
- Summarize bug fixes from `git log` since cycle end
- List pitches shaped during cooldown
- Recommend candidates for the next betting table
- Write `specs/retros/cooldown-after-<NN>.md`

### 7. Report

Print:
- Pitch outcome (`shipped` or `shelved`).
- Path to the cooldown report.
- **The recommendation message that the `cooldown-report` agent emitted** in step 6, verbatim — surface it here so the user sees it directly in `/cooldown`'s output without having to open the report file. The agent emits exactly one of three forms (single-winner / no-shaped / multiple-ambiguous, see its **Output** section); echo whichever it chose. Do **not** fall back to a generic "review the report" or "what's next?" line — that defeats the recommendation discipline (issue #25).
