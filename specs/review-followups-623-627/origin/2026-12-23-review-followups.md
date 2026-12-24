# Review follow-ups for PR #623 (release map generator) and PR #627 (review view)

This is the origin of the work: there is no GitHub issue. An external reviewer
(a separate agent, not the owner) reviewed both pull requests on 2026-12-23,
approved both, and listed the items below as follow-ups. The owner passed the
review on, and the reviewer and the orchestrating session agreed the order:
merge both PRs as approved, fix these in one small follow-up PR. The text
between the rules is the reviewer's, verbatim.

Both PRs are still open, so this branch (`fix/release-map-review-view-followups`)
is cut from a merge of their two heads (`ff1bb68` and `fe27d31`, merge commit
`cfdd8c5`, local ref `base/followups-623-627`). The follow-up PR will close
no issue: issue #576 is closed by PR #623, and issue #532 stays open.

---

## PR #623, at `ff1bb68`

```markdown
**Importance: should fix (follow-up is fine)**

**Affected code** (`scripts/lib/release_map.py:299-301`, `:435`):

    if line.startswith(FENCE):
        fenced = not fenced
    if not fenced and line.startswith(marker):

**Issue:** nothing checks that a fence is closed. An unclosed fence under `### Added` turns every later `### ` heading into plain text: the page is written with exit 0 and no upgrade steps. A second `### Highlights` group also silently replaces the first.

**Proposed fix:** raise "a fenced block is not closed" when a group ends inside a fence, and "### Highlights is given twice" on a repeat.
```

```markdown
**Importance: nit**

**Affected text** (`specs/release-map-generator/collaboration/build-review-phase-1.md`, Summary; `scripts/lib/release_map.py:175`; `tests/test-release-map.sh:424-425`):

**Issue:** the review record claims the refused-link path keeps `[label](target)` regardless of `links`; the code does not (`links=False` gives the bare label). The PR body describes it correctly. Separately, the last test assertion fails on any uncommitted file in `docs/visual`, which is the state `docs/releasing.md` puts you in.

**Proposed fix:** correct the record or align the code, and restrict the status check to the two hand-built pages.
```


## PR #627, at `fe27d31`

```markdown
**Importance: should fix (follow-up is fine)**

**Affected code** (`scripts/session_analytics/api/run_review.py:91-96`, `:802-807`):

    real = _real(path)
    if real is None or not any(real.startswith(r + os.sep) for r in roots):
        return None
    return real if os.path.isfile(real) else None

**Issue:** containment asks only whether the resolved file is inside the ledger. Reproduced: `phase-1/test-2.log` as a symlink to `phase-1/build-result.json` is served, although the direct id is refused. A hard link to an outside file is served too, and the open can be raced through a swapped directory. All need write access in the ledger, which a build session has.

**Proposed fix:** refuse a listed entry that is a symlink or has more than one link, and open component by component with `O_NOFOLLOW`.
```

```markdown
**Importance: should fix (follow-up is fine)**

**Affected code** (`scripts/session_analytics/api/run_review.py:604`, `:358`, `:498`):

    review = ledger / f"{C.LEDGER_PHASE_DIR_PREFIX}{key}" / C.LEDGER_REVIEW_DIR

**Issue:** `key` is a raw `state.json` key. A key of `1/../../../../../outside` returns the findings text of a file outside the ledger. The escalation and summary reads have the same gap.

**Proposed fix:** accept only keys matching `^\d+$`, and pass every parsed read through `_contained`.
```

```markdown
**Importance: nit**

**Affected code** (`scripts/session_analytics/api/run_review.py:59-61`, `:331`; `scripts/session_analytics/constants.py:417-419`):

**Issue:** `schema_version` is never read, so an unknown state version renders every gate as "missing" with no warning. `git log` runs the repository's `gpg.program` when `log.showSignature` is set. The three patterns end in `$` and accept a trailing newline.

**Proposed fix:** show a banner for an unknown version, pass `-c log.showSignature=false`, and use `re.fullmatch`.
```


The reviewer's note to the owner on the #627 items: "I approved because the
API is local-only and every exploit needs write access inside the project's
ledger. The catch is that a build session has that access, so the page's
claim that build-session results are never served is not strictly true."

---
