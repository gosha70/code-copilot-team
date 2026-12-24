# Origin alignment check — increment-spec-artifacts

Checked 2026-12-23, after planning, before the build.

Origin: issue #631, "validate-spec.sh and check-origin-alignment.sh ignore
increment (s<N>) plan artifacts" (read in full, with both patches it quotes;
it has no comments). Snapshot: `origin/2026-12-23-issue-631.md`.

Origin claim:
> Increment SDD artifacts live beside a shipped feature's base docs in the
> same specs/<feature-id>/ directory, named s<N>-plan.md + s<N>-spec.md +
> s<N>-tasks.md. Both repo gates read only the base plan.md / spec.md, so
> they report PASS while an increment's artifacts go unchecked.
> validate-spec.sh: validate s<N> increments sharing a spec dir: s<N>-plan.md
> frontmatter (spec_mode in full/lightweight, feature_id, status
> draft/approved, origin: present) + s<N>-spec.md required sections (User
> Scenarios / Requirements / Constraints, no unresolved [NEEDS
> CLARIFICATION]) + s<N>-tasks.md for full. Additive: only matches files
> named s[0-9]*-plan.md. check-origin-alignment.sh: every s<N>-plan.md must
> carry an origin: block with at least one identifier (issue / urls /
> transcripts); the latest alignment record must not be older than
> s<N>-plan.md or s<N>-spec.md (exit 4 stale otherwise). Port the same
> checks into CCT's validate_spec_dir / staleness sections rather than
> applying the diff verbatim.

Working claim:
> `validate-spec.sh` validates every increment of a spec directory after
> the base: the plan's `origin:`, `spec_mode` (full or lightweight),
> `feature_id` and `status` (draft or approved), the increment spec with its
> three headings and no unresolved clarification marker, and the increment
> tasks file for `full`, with one pass or fail line per increment.
> `check-origin-alignment.sh` requires an `origin:` with at least one
> identifier in every increment plan (exit 5) and a record that is not
> older than any increment plan or spec (exit 4), dated by the rule the
> script already uses for the base files. A directory with no increment
> file gives the same result as before, which a script in the bundle
> checks over every existing bundle. Both skills, the command, one doc page
> and the CHANGELOG describe the convention. The driver is not changed.

Mismatches:
  - none against what the origin requires. Where the spec differs from the
    two patches, it is stricter or follows this repository's current code,
    and each point is recorded in spec.md under "Decisions taken without
    the owner":
    - the prefix is `s` plus digits only; the patch's glob also matches
      names such as `s2a-plan.md` (decision 1);
    - an increment spec or tasks file without its plan fails; the patch
      would leave it unchecked (decision 2);
    - a base with the `internal` exemption that has increments is still
      gated; the patch's checks sit after that early exit (decision 5);
    - staleness is decided by commit order for tracked, unmodified files,
      as the base files are since #611, not by the modification times of
      the patch (decision 6); the patch's empty-array loop is also written
      differently because it fails on Bash 3.2 under `set -u`.
  - Not in the origin and not built: the driver building an increment, and
    the Pi runtime's copy of the gate. Both are named in spec.md under
    "What is not built".

Re-checked after one change to the plan, made on the orchestrator's notice
that no agent of this batch can edit a file under a `.claude/` directory:
the edit to `claude_code/.claude/commands/origin-check.md` was taken out of
the tasks and written into spec.md under "Left for the owner" with its exact
text. The working claim above changes in one clause: "the command" is no
longer among the files that describe the convention. The origin asks for
the two scripts and does not name the command, so nothing the origin
requires is dropped.

Verdict: aligned
Confidence: high
