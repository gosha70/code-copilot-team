---
feature_id: review-followups-623-627
spec_mode: full
status: approved
date: 2026-12-23
issue: none
origin:
  transcripts:
    - specs/review-followups-623-627/origin/2026-12-23-review-followups.md
---

# Spec: review follow-ups for the release map generator and the review view

There is no GitHub issue. The origin is an external review of two open pull
requests, PR #623 (the release map generator, issue #576) and PR #627 (the
review view, first step of issue #532), made on 2026-12-23. **The reviewer is
a separate agent, not the owner.** It approved both pull requests and listed
five comment blocks as follow-ups; the owner passed the review on, and the
agreed order is to merge both as approved and correct these in one small pull
request. The review's text is kept verbatim in
`origin/2026-12-23-review-followups.md`.

This pull request is linked to no issue: issue #576 belongs to PR #623, and
issue #532 stays open. The branch is cut from a merge of the two pull
requests' heads.

Every item below was reproduced on this branch before it was planned (see
"What was reproduced"). The scope is the reviewer's five blocks and nothing
else. Neither feature is redesigned.

## User Scenarios

### US1: A release map is not written from a CHANGELOG section it misread (Priority: HIGH)

A maintainer writes a release's CHANGELOG section and runs
`scripts/generate-release-map.sh X.Y.Z`. If a fenced block in the section is
never closed, or the section has two `### Highlights` groups, the command
stops, names the file, the line and the rule, and leaves the page as it was.
Today it writes a page with no upgrade steps, or with the first group's
highlights gone, and exits 0.

### US2: The review view serves only the files it lists (Priority: HIGH)

A person opens `/runs/<key>` for a run whose ledger a build session could
write to. A listed evidence name that is a symlink, a hard link to another
file, or a path through a swapped directory returns no text. A `state.json`
whose phase key or escalation entry points out of the ledger adds nothing
from outside it to the record. A state file in a version the view does not
know says so at the top of the page.

## Requirements

### The release map generator (PR #623)

- **FR-1 A fenced block that is not closed stops the command.**
  `split_headings` in `scripts/lib/release_map.py` is the first reader of the
  CHANGELOG section, of the notes body and of each notes section. When the
  lines it is given end inside a fenced block, it raises the library's error
  with the message `a fenced block is not closed` and the line of the fence
  that opened the block. The command exits 1, names the file and the line,
  and leaves the page on disk as it was (the parent's FR-2). This holds for
  the section's summary, for every `###` group including the last, and for
  the notes, where `blocks()` raises the same message today.
- **FR-2 A derived group given twice stops the command.** In `read_changelog`,
  a second `### Highlights` group raises `### Highlights is given twice` with
  that heading's line. A second group whose name ends in "upgrade notes" (any
  case, the parent's FR-4) raises `### <its name> is given twice: the section
  already has upgrade notes` with its line. Exit 1, page unchanged.
- **FR-3 The review record is corrected, the code is not changed.** The
  Summary of `specs/release-map-generator/collaboration/build-review-phase-1.md`
  says the refused-link path of `inline()` keeps `[label](target)` "regardless
  of `links`". The code does that only with `links=True`; with `links=False`
  (text inside a button) every link, refused or not, shows its label alone,
  as the function's docstring and PR #623's description say. A dated
  correction is appended to the record under its own heading, after the
  Findings; the peer reviewer's own sentences stay as written and the
  frontmatter is not touched. One assertion in `tests/test-release-map.sh`
  pins the behaviour: `render '[x](javascript:y)' 0` prints `x`.
- **FR-4 The last assertion looks only at the two hand-built pages.** "the
  hand-built pages are what git has" fails today on any uncommitted file
  under `docs/visual`, which is where `docs/releasing.md` has a maintainer
  write the new page before committing it. The `git status` part is given the
  two paths of `HAND_BUILT` and not the directory.
- **FR-5 The words follow.** `docs/releasing.md`, "The release map notes",
  says that an unclosed fenced block and a second `### Highlights` or upgrade
  notes group stop the command. The `[Unreleased]` entry "The release map is
  generated." in `CHANGELOG.md` gains one sentence saying the same; no new
  entry is added.

### The review view (PR #627)

- **FR-6 One way to open a file under the ledger or the spec directory.**
  `scripts/session_analytics/api/run_review.py` gets one function that opens
  a path given as a base directory (the ledger or the spec directory) and a
  relative path: it opens the base directory's real path, then each
  component of the relative path in turn with `dir_fd` and `O_NOFOLLOW`
  (`O_DIRECTORY` for every component but the last, `O_NONBLOCK` on the
  last), and accepts the result only when `fstat` on the open descriptor says
  it is a regular file with exactly one link. Anything else gives nothing: a
  symlink at any component, also one that points inside the ledger; a file
  with more than one hard link; a directory, a FIFO, a missing file. The text
  is read from that same descriptor, so nothing is resolved twice. On a
  platform whose `os.open` has no `dir_fd` or no `O_NOFOLLOW`, the function
  gives nothing (fail closed).
- **FR-7 Served text goes through it.** `evidence_text` reads through FR-6,
  and `exists` in `evidence_entries` is the answer of the same function, so
  the list never says a file exists that the route will not serve. `_contained`
  and its `realpath` prefix test are removed, not kept beside it.
- **FR-8 Every parsed read goes through it.** Every file `run_review.py`
  reads to build the record is read through FR-6: `state.json`,
  `events.jsonl`, an escalation named by a string in `state.json`, a phase's
  `review/loop-summary.json` and `review/findings-round-<n>.json`, the frozen
  contract, `verification-results.json` and the termination file. A refused
  file reads as an absent or unreadable one does today (a gate is `missing`
  or `inconclusive`, an escalation is open and "unreadable", findings are
  `readable: false`); a refused `state.json` means the run is not found.
  No refused read may make a gate `passed`. The line parsing of
  `events.jsonl` is shared with `api/auto_build.py`, not copied.
- **FR-9 A phase key is a number or it reaches no path.** A key of
  `state.json`'s `phases` is used to build a path only when the whole key is
  ASCII digits (`[0-9]+`, applied with `re.fullmatch`). In `run_review.py` a
  phase with any other key is left out of `phases` and `gates`, and a notice
  (FR-10) says how many keys were not read. In `api/auto_build.py`, whose
  `_phases` and `_phase_session` feed the `run` object inside the record and
  the Runs list, such a key reads no file: the row stays, with no rounds, no
  review verdict and no session.
- **FR-10 Notices.** The record gains `notices`, a list of strings, empty
  when there is nothing to say. Three things add one: a ledger in the
  archive directory, saying that the run is archived and that
  `/review-decide`, a sign-off line and `--resume` act on the project's
  current run; a `schema_version` in
  `state.json` that is absent or not in the versions the view knows (a
  constant, today only `1`), saying which version was found, which the view
  knows, and that states shown as missing may be the view not understanding
  the file; and phase keys left out under FR-9. The page shows each notice in
  a banner above its first section, and nothing when the list is empty.
- **FR-11 git does not run the repository's signature program.** Every git
  command `_git` runs carries `-c log.showSignature=false`, so `git log` on a
  repository that sets `log.showSignature` does not start its `gpg.program`,
  and its output stays one line per commit.
- **FR-12 The patterns match the whole value.** `FEATURE_ID_PATTERN`,
  `GIT_COMMIT_ID_PATTERN` and `EVIDENCE_NAME_PATTERN`, and the phase directory
  pattern in `run_review.py`, are applied with `re.fullmatch` at every use, so
  a value ending in a newline is refused.
- **FR-13 The words follow.** `docs/auto-build.md`, "The Review View", and
  the two route paragraphs of `scripts/session_analytics/README.md` say what
  is refused (a symlink at any component, a file with more than one link),
  that the record has `notices`, and the limit below in plain words. The
  `[Unreleased]` entry "A review page for one auto-build run." in
  `CHANGELOG.md` gains the same in one or two sentences; no new entry is
  added. `expected-review.json` is regenerated for the new field.

## Constraints / What NOT to Build

- **The limit that stays, and must be written down (FR-13).** A session that
  can write in the ledger can put any text in a file with a listed name. The
  closed list says which names are read; it does not say who wrote them. So
  "build and fix session results are not listed" stays true and "are never
  served" is not claimed anywhere.
- A hard link whose other name was removed has one link and is then a file
  of the ledger like any other. Not detected, and stated in the docs.
- The reads `api/auto_build.py` makes for the Runs list (`scan_runs`,
  `run_detail`) are not rerouted through FR-6. They belong to an earlier
  feature; only FR-9's key rule touches them, because their output is part of
  the review record.
- `specs/release-map-generator/spec.md`, `specs/ide-review-view/spec.md` and
  both `plan.md` files are not edited (see decision 3).
- No change to the evidence list, to the seven gate states, to the page's
  sections, to the release map's template or to its fixture page.
- No new configuration key, no new dependency, no new file outside this
  bundle.
- **Test fixtures.** Every hostile fixture (a symlinked log, a hard link to a
  file outside the ledger, a crafted phase key, a symlinked escalation, a
  stand-in signature program) is built by the test inside its own temporary
  directory, and each test asserts that the outside file's marker text is not
  in what the route or the record returns. No fixture raises a real crash
  signal: the stand-in signature program writes a marker file and exits 1.

## What was reproduced

On this branch, at the merge of the two heads, in a temporary directory:

| Reviewer's item | Result |
|---|---|
| #623: an unclosed fence under a `###` group turns later headings into text | Reproduced: with a group holding an unclosed fence before `### Upgrade notes`, the page is written, exit 0, with no upgrade step. Also with the fence in the section's last group. In the notes the command already stops (`blocks()`). |
| #623: a second `### Highlights` replaces the first | Reproduced. The same holds for a second upgrade notes group (see decision 1). |
| #623 nit: the record's sentence against `links=False` | Reproduced: `inline('[x](javascript:y)', ctx, links=False)` gives the label alone. |
| #623 nit: the last assertion and `docs/visual` | Confirmed by reading: `git status --porcelain -- docs/visual` covers the directory. |
| #627: a symlinked listed log is served | Reproduced: `phase-1/test-2.log` → `phase-1/build-result.json` returns the result's text; the direct id returns nothing. |
| #627: a hard link to an outside file is served | Reproduced. |
| #627: the open can be raced | Not run as a race. By reading: `_contained` resolves the path, then `os.open` resolves it again; `O_NOFOLLOW` covers only the last component. |
| #627: a raw phase key reads findings outside the ledger | Reproduced with the key `1/../../../../../outside`: the outside file's findings text is in `phases[].findings`. |
| #627: "the escalation and summary reads have the same gap" | Partly as described. Neither can be reached with a `/` in the key or the id: gates are built only for keys `int()` accepts, and an escalation id must match the name pattern. Both do follow a symlink out of the ledger (reproduced for an escalation). The same raw-key read exists in `api/auto_build.py` (`_phases`, `_phase_session`), which the review names nowhere and whose output is in the record. |
| #627 nit: `schema_version` is never read | Confirmed. A state with version 99 and today's shape renders as usual, with no warning; "every gate missing" would follow only from a changed shape. |
| #627 nit: `log.showSignature` | Reproduced with a commit carrying a signature header and a stand-in `gpg.program`: the program runs, and its absence with `-c log.showSignature=false`. |
| #627 nit: `$` accepts a trailing newline | Reproduced for all three patterns. |

## Success Criteria

- **SC-1** On a copy of the fixture: an unclosed fence in a `###` group
  before `### Upgrade notes`, one in the section's last group, and one in the
  section's summary each exit 1 with `a fenced block is not closed`, name
  `CHANGELOG.md` and the fence's line, and write no page.
- **SC-2** On a copy of the fixture: a second `### Highlights` and a second
  upgrade notes group each exit 1 with `is given twice` and write no page.
- **SC-3** `bash tests/test-release-map.sh` passes with an untracked file
  present in `docs/visual` (run once by hand during the build, and the file
  removed again); the comparison of the two hand-built pages with `HEAD` is
  unchanged.
- **SC-4** In `test_run_review.py`, for a listed evidence name that is (a) a
  symlink to an unlisted file of the same ledger, (b) a hard link to a file
  outside the project, (c) a regular file under a symlinked phase directory:
  `exists` is false, the route's function returns nothing, and the outside
  marker text appears nowhere.
- **SC-5** With a phase key that walks out of the ledger to a directory
  holding `review/findings-round-1.json` and `review/loop-summary.json`, and
  with an escalation file that is a symlink to an outside JSON file: the
  outside marker text is nowhere in the serialized record (its `run` object
  included) nor in `scan_runs`' output; the record has a notice for the key.
- **SC-6** A state with `schema_version` 99, and one with none, each give one
  notice; the committed fixture gives none. `states-check` renders a banner
  for a record with a notice and none for the fixture.
- **SC-7** In a temporary repository with `log.showSignature` on and a
  stand-in `gpg.program`, the record lists the commit after the reviewed one
  and the stand-in was not run.
- **SC-8** A feature id, a commit id and an evidence name ending in a newline
  are each refused.
- **SC-9** `test.command` of `automation.json` passes after each phase.

## Decisions taken without the owner

1. **A second upgrade notes group is refused too (FR-2).** The reviewer names
   only `### Highlights`. The upgrade group is assigned two lines below it in
   the same way and loses its first group in the same silence (reproduced),
   and "no upgrade steps" is the harm the reviewer's own block describes.
   Correcting one and leaving the other would leave the defect in place.
2. **The review record is corrected by an appended note; the code stays
   (FR-3).** Aligning the code would make a refused link inside a button
   print `[label](target)` to satisfy a sentence, against the docstring and
   the pull request's own description, and would be a behaviour change no one
   asked for. Rewriting the peer reviewer's sentence would make the record
   say something its reviewer did not. An appended, dated correction is the
   smaller honest change.
3. **The two parents' `spec.md` and `plan.md` are not edited.** No sentence
   in them becomes false: the new refusals are additional rules under the
   release map's FR-2, and the review view's FR-10 and SC-4 still hold. An
   edit would make each parent's origin-alignment record stale (exit 4), and
   for `ide-review-view` a fresh record would also outdate its
   `origin-divergence.md`, which is the owner's to renew. The rules are
   stated here and in the user-facing documents instead.
4. **`api/auto_build.py` gets FR-9's key rule** although the review does not
   name the file: its per-phase reads use the same raw key and their output
   is the `run` object inside the review record, so the record would still
   carry outside text without it. Nothing else in that file changes.
5. **A phase with a non-numeric key is left out and counted in a notice**,
   not dropped silently: the page must not hide what it did not read.
6. **Exactly one hard link is required**, as the reviewer proposes. A listed
   file that someone hard-linked on purpose is no longer served; the docs say
   so.
7. **No `dir_fd` or no `O_NOFOLLOW` means nothing is served.** Session
   Analytics is tested on macOS and Linux, which have both.
8. **The CHANGELOG entries of the two features are amended, not joined by a
   new entry.** Both features are unreleased, so a reader of the next release
   notes should find one entry per feature. The one earlier review follow-up
   found in the history, PR #593, added its own entry; it had an issue of its
   own and shipped a new example file, and this has neither.
9. **`pr.closes` is `"none"`**, the driver's spelling for a pull request that
   is linked to no issue. An empty list means "fall back to the plan's origin
   issue" to the driver and would be refused under a profile that opens a
   pull request.
