---
feature_id: review-followups-623-627
spec_mode: full
risk_category: integration
justification: |
  Two small sets of corrections from one review. One of them changes which
  files a local API route will read (a trust boundary) and adds a field to an
  API record and a banner to a Studio page, so full mode.
status: approved
date: 2026-12-23
issue: none
origin:
  transcripts:
    - specs/review-followups-623-627/origin/2026-12-23-review-followups.md
  origin_claim: |
    An external reviewer (a separate agent, not the owner) approved PR #623
    and PR #627 and listed five comment blocks as follow-ups, to be corrected
    in one small pull request after both merge. For #623: "nothing checks
    that a fence is closed ... A second `### Highlights` group also silently
    replaces the first", and as a nit "correct the record or align the code,
    and restrict the status check to the two hand-built pages". For #627:
    "refuse a listed entry that is a symlink or has more than one link, and
    open component by component with `O_NOFOLLOW`"; "accept only keys
    matching `^\d+$`, and pass every parsed read through `_contained`"; and
    as a nit "show a banner for an unknown version, pass
    `-c log.showSignature=false`, and use `re.fullmatch`".
---

# Plan: review follow-ups for the release map generator and the review view

Approved under the owner's standing instruction of 2026-12-22 for this batch
(plan and implement without a human in the loop; the owner reviews the PR).

The reviewer is a separate agent, not the owner. This pull request is linked
to no issue.

## Files

| File | Change | Requirement |
|---|---|---|
| `scripts/lib/release_map.py` | `split_headings` takes the file's path and raises when its lines end inside a fence; `read_changelog` refuses a second Highlights or upgrade notes group. Its three callers pass the path. | FR-1, FR-2 |
| `tests/test-release-map.sh` | Refusal cases on copies of the fixture; the `links=False` pin; the last assertion narrowed to `HAND_BUILT`. | FR-1 to FR-4 |
| `specs/release-map-generator/collaboration/build-review-phase-1.md` | An appended `## Correction (2026-12-23)` section. Frontmatter and the reviewer's text untouched. | FR-3 |
| `docs/releasing.md` | One or two sentences in "The release map notes". | FR-5 |
| `CHANGELOG.md` | The two features' own `[Unreleased]` entries amended. | FR-5, FR-13 |
| `scripts/session_analytics/api/run_review.py` | The one opener (FR-6); `evidence_text`, `exists` and every parsed read through it; the key rule; `notices`; the git option; `fullmatch`. `_contained` goes. | FR-6 to FR-12 |
| `scripts/session_analytics/api/auto_build.py` | The key rule in `_phases` / `_phase_session`; the event-line parsing callable on an open file so `run_review.py` shares it. | FR-8, FR-9 |
| `scripts/session_analytics/constants.py` | The phase key pattern and the known state schema versions as named constants. | FR-9, FR-10 |
| `scripts/session_analytics/tests/test_run_review.py` | The tests of SC-4 to SC-8. | FR-6 to FR-12 |
| `scripts/session_analytics/tests/fixtures/review_view/expected-review.json` | Regenerated: gains `"notices": []`. No other difference is expected; any other is a defect to explain. | FR-10 |
| `studio/lib/api.ts` | `notices: string[]` on `RunReview`. | FR-10 |
| `studio/components/RunReview.tsx` | The banner, one per notice, above the first section, in the page's existing styles. | FR-10 |
| `studio/scripts/states-check.mjs` | A record with a notice renders the banner; the fixture renders none. | FR-10 |
| `docs/auto-build.md` | "The Review View": what is refused, `notices`, the limit. | FR-13 |
| `scripts/session_analytics/README.md` | The two route paragraphs: the same, and `notices` in the record's field list. | FR-13 |

Not changed: both parents' `spec.md` and `plan.md` (spec.md, decision 3), the
evidence list, the release map template and its fixture page, any workflow.

## Design

### Release map

`split_headings(lines, marker, path)`: track the line number of the fence
that opened the current block; at the end of the lines, if a block is open,
`raise ReleaseMapError(path, "a fenced block is not closed", <that line>)`.
The three calls are in `read_notes` (twice) and `read_changelog`. The scan for
`* ` and `+ ` bullets and the counting loop in `read_changelog` keep their own
fence toggles; with FR-1 in front of them they can no longer end inside a
block.

In `read_changelog`'s loop over the groups: before assigning
`out["highlights"]` or `out["upgrade"]`, raise if it is already set, with the
group's heading line (`num`).

The messages are the ones in spec.md, FR-1 and FR-2, word for word, because
the tests match on them.

### Review view

One opener, private to `run_review.py`:

```
_open_inside(base: Path, rel: str) -> Optional[tuple[int, os.stat_result]]
```

- `rel` is split on `/`; an empty part, `.` or `..` gives `None`.
- The base is opened as `os.open(os.path.realpath(base), O_RDONLY | O_DIRECTORY)`.
  The base itself (the ledger directory the scan found, the spec directory
  under the project) may sit under symlinks the owner made, as `/tmp` does on
  macOS; what is below it may not.
- Each directory part: `os.open(part, O_RDONLY | O_DIRECTORY | O_NOFOLLOW, dir_fd=parent)`.
  The last part: `os.open(part, O_RDONLY | O_NONBLOCK | O_NOFOLLOW, dir_fd=parent)`.
  Every directory descriptor is closed on every path out, also on an error.
- `fstat` of the last descriptor: `S_ISREG` and `st_nlink == 1`, else close
  and `None`.
- `OSError` anywhere gives `None`. If `os.open not in os.supports_dir_fd` or
  `os.O_NOFOLLOW` is missing, `None`.

On top of it: a bounded text read for `evidence_text` (the loop that is there
now, on the returned descriptor) and a JSON read for the parsed files
(`json.load` on the descriptor; `OSError` and `ValueError` give `None`, as
`AB._read_json` does). `evidence_entries` calls the opener and closes the
descriptor to answer `exists`. An entry's `path` is project-relative today;
the opener is given the area's base and the entry's relative path, both of
which `evidence_entries` already has, so nothing is re-derived from a joined
path.

The race the reviewer names is closed by construction, not by a test: no path
is resolved and then opened again, and no component is followed if it is a
symlink at the moment it is opened.

Phase keys: one compiled pattern from a constant (`[0-9]+`, ASCII on
purpose: `\d` and `int()` also take other scripts' digits, spaces and `_`).
`run_review.py` filters `state["phases"]` once and uses the filtered mapping
in `_phases`, the gate loop and `_branch_staleness`. `auto_build.py` checks
the key before `_read_json` and `_phase_session`.

Notices are built in `review_record` after the state is read and put in the
record before `_scrub`, so no notice can carry an absolute path. They contain
counts and version numbers, never a key's text.

`_git`: `["git", "-c", "log.showSignature=false", "-C", real, *args]`. One
place, every command.

## Test strategy

`tests/test-release-map.sh`, each on `fresh` copies with the suite's `edit`
and `run_on` helpers:

- an unclosed fence in a new `###` group placed before `### Upgrade notes`;
  one at the end of `### Security` (the last group); one in the summary: exit
  1, the message, `CHANGELOG.md:<line>`, no page (`page_kept` or its
  equivalent in the suite);
- a second `### Highlights`; a second `### Upgrade notes`: exit 1, the
  message, no page;
- an unclosed fence in the notes still stops with the same message;
- `render '[x](javascript:y)' 0` prints `x`;
- the last assertion with `git status --porcelain -- "${HAND_BUILT[@]}"`.

`scripts/session_analytics/tests/test_run_review.py`, all in the suite's
temporary directories (`_Temp`), each asserting on a marker string written
only to the outside file:

- evidence: symlink to an unlisted ledger file; hard link (`os.link`) to a
  file outside the project; a regular file below a symlinked `phase-1`;
  each `exists: false` and `evidence_text(...) is None`. The existing
  "symlink leaving the ledger" test keeps passing. A plain file is still
  served, cut at the limit, as before;
- a crafted phase key (`"1/" + os.path.relpath(outside, ledger / "phase-1")`)
  with `review/findings-round-1.json` and `review/loop-summary.json` in the
  outside directory; an escalation named by a string whose file is a symlink
  to an outside JSON file: the marker is not in `json.dumps(record)` and not
  in `json.dumps` of `scan_runs(...).runs`; the notice is there; the
  escalation is open and unreadable;
- `schema_version` 99 and absent: one notice each; the fixture: none;
- git (skipped without git, as the suite's other git tests are): a temporary
  repository with `log.showSignature=true` and `gpg.program` set to a script
  in the temporary directory that appends to a marker file and exits 1; a
  commit object with a `gpgsig` header written with `git hash-object -t
  commit -w` and put on the run's branch with `git update-ref`; the record's
  `commits_after` holds that commit and the marker file does not exist. No
  real gpg and no signal;
- the three patterns and the phase directory pattern refuse a value ending
  in `\n`.

`studio/scripts/states-check.mjs`: the banner for a notice, none for the
fixture.

Not automated: `tests/release/ui_checks.sh` (it needs a browser and a running
stack; the parent ran it once by hand). The banner is plain text in an
existing style, checked by `states-check` at the level of what is rendered.

## test.command

Both parents' gates in one command: `check-doc-accuracy.sh --counts-only`,
`tests/test-doc-gates.sh`, `validate-workflows.sh` and
`tests/test-release-map.sh` from the release map's; the Session Analytics
pytest run (with the same one deselection) and the Studio's `states-check`
and `build` from the review view's; `validate-spec.sh` for this bundle; and
`validate-collaboration.sh`, because FR-3 edits a collaboration record. It
sets `LC_ALL`, puts node 24 first on `PATH`, and runs nothing that drives a
desktop. On the branch before the build it passes in about six minutes,
most of it the pytest run; `timeout_sec` is 2400.

The Studio steps need `studio/node_modules`, which git does not track. For
this worktree it was copied from the review view's worktree after checking
that `package.json` and `package-lock.json` are byte-identical; in a fresh
checkout, `npm ci` in `studio/` first.

## Phases

1. **US1** the release map items (FR-1 to FR-5).
2. **US2** the review view items (FR-6 to FR-13).

Each leaves `test.command` passing. They share only `CHANGELOG.md`, each
amending a different entry.

## Risks

- **A legitimate evidence file with two links is no longer served.** Stated
  in the docs (spec.md, decision 6). The driver writes its ledger files by
  write-and-rename, which leaves one link.
- **`expected-review.json` changing by more than the new field** would mean
  a parsed read that used to succeed is now refused in the committed fixture
  (a symlink or a link count there). The builder explains any such difference
  instead of regenerating over it.
- **The CHANGELOG's own sections** were checked against FR-1 and FR-2 before
  planning: no section has a fence at the start of a line or a repeated
  Highlights or upgrade notes group, so the "real data" test of the parent
  keeps passing.
- **A `## ` line inside a fenced block of the CHANGELOG section** still ends
  the section in `read_changelog` (it is not fence-aware there). With FR-1
  that now stops the command with the unclosed-fence message instead of
  writing a short page. Not widened further.
- **Close keywords.** Commit messages and the pull request body name PR #623,
  PR #627, issue #576 and issue #532 without a closing verb in front of any
  of them.
