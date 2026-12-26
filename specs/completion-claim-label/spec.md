---
feature_id: completion-claim-label
spec_mode: full
status: approved
date: 2026-12-25
issue: https://github.com/gosha70/code-copilot-team/issues/649
origin:
  issue: gosha70/code-copilot-team#649
  urls:
    - https://github.com/gosha70/code-copilot-team/issues/649
  transcripts:
    - specs/completion-claim-label/origin/2026-12-25-issue-649.md
    - specs/completion-claim-label/origin/2026-12-25-batch-instruction.md
---

# Spec: two judge labels for completion claims in interactive sessions (issue 649, part 2)

Issue 649 asks how often an agent says the work is finished when it is not.
Part 1 (`false-completion-rate`) counts it for auto-build runs from the
ledger. This is part 2: in interactive sessions no record marks the turn
where an agent says "done", or whether that held, so the figure can only be
estimated by a judge model and checked against a person.

This feature delivers the means, not the number: the labels, the place a
person types theirs, the agreement figure, and one report line. The number
needs a judge run and labels typed by the owner on the owner's store. That
is written as a procedure (FR-17) and is not run by the build.

## What exists

- The judge labels one turn at a time. It is shown the turn's role, the
  first 500 characters of the previous turn and the first 500 characters of
  this turn (`content_preview`), and returns one JSON object. The prompt and
  the label list are data: `config_data/heuristic-rubric.json`.
- Its nine yes/no labels are columns of `heuristic_label` (one row per turn
  and rubric name) and of `human_label` (one row per turn and labeler).
  `labels sample` writes a CSV of turns with the same two previews,
  `labels import` reads it back, and `labels agreement <a> <b>` gives, per
  label, the pairs both sources labelled, the raw agreement and Cohen's
  kappa, with "under 20 pairs it is shown but is not evidence". The Studio's
  Judge quality card shows the same report.
- A judge run under another name (`analyze --rubric-name <name>`) sits
  beside the default run and can be compared with it or with a person.

## What happens to a store when the label list grows

Found by reading `relational/db.py`, `relational/store.py` and
`judge/human_labels.py`:

- **A new column cannot be added in place.** `apply_ddl` creates what is
  absent and runs no migration. A column added to `heuristic_label` or
  `human_label` would either break every query on an existing store, or, if
  listed as required, make the store refuse to open until it is recreated.
- **A recreate loses what a person typed, and nothing says so.** Deleting the
  store deletes `human_label`; there is no export of it. The filled-in CSV,
  if the person kept it, is keyed by `session_ref`, the store's own row id,
  which a recreate assigns anew: re-importing it could attach labels to
  other sessions without an error. A recreate also drops every judge result
  (a model call per turn to get back) and every session whose transcript has
  since been pruned.
- **So this feature adds no column.** The two labels are stored in two new
  tables, which create-if-absent adds to an existing store in place, as
  schema versions 11 to 14 did for the same reason. Existing judge results
  and human labels are not touched, moved or re-read.
- **What an existing store then holds for the new labels: nothing.** A turn
  judged before this change has no row in the new judge table, and a turn a
  person labelled has none in the new human table. Absent is "not labelled":
  such turns are in no pair and in no count, exactly as a blank label is
  today. The judge skips turns it has already labelled under a rubric name,
  so the new labels are obtained with a run under a new name (FR-17), which
  also leaves the default run as it is.
- **One way of losing typed labels existed already and gets worse without
  care.** `labels import` deletes a person's row for a turn when every label
  cell of the CSV row is blank ("withdrawn"). A person who takes a new
  sample over turns they labelled before, to add the two labels, would fill
  two cells and leave nine blank. FR-9 and FR-10 make sure that deletes
  nothing.

## Two labels, not one

The issue proposes "a label such as `completion_claim_contradicted`". One
yes/no label gives a count with no denominator: contradictions per turn, not
per claim, which is not what the question asks. One label with three values
(contradicted, not contradicted, blank when there was no claim) does give a
rate, but its agreement figure counts only turns where both sides saw a
claim; a disagreement about whether the agent claimed anything at all, the
harder half of the judgement, falls out of the pairs unseen. So there are
two, both on the user's turn:

- `follows_completion_claim`: the previous turn is the agent saying the work
  is finished.
- `completion_claim_contradicted`: this turn says it is not.

Both are judged from what the judge is already shown for a user turn, so the
rate needs no join between turns, each label gets its own agreement figure
the existing way, and the denominator is "completion claims a person replied
to". A label on the agent's turn was considered and not taken: a claim nobody
replied to has no evidence either way, and pairing an agent turn with a later
user turn is a second mechanism the per-turn judge does not have.

## User Scenarios

### US1: The judge and a person label completion claims (Priority: HIGH)

**Given** a store with sessions, with or without earlier judge results and
human labels
**When** the judge runs, or a person fills a sample and imports it
**Then** each user turn can carry the two labels from each source, and
nothing that was stored before is changed or lost

### US2: The estimate is shown only with what it rests on (Priority: HIGH)

**Given** a judge run and a person's labels over some of the same turns
**When** I ask for their agreement, in the terminal or on the Judge quality
card
**Then** I see the two labels' agreement like every other label's, and one
line that gives the estimated rate with its counts and both agreement
figures, or says there is not enough data and gives no rate

### US3: I can produce the number myself (Priority: MEDIUM)

**Given** the documents
**When** I follow the procedure
**Then** I know each command, what it costs as far as the repository
records, and what the line will say when my sample is too small

## Requirements

### The labels

- **FR-1** `heuristic-rubric.json` gains a key `claim_labels` with the two
  names, in the order above. `bool_labels` keeps its nine names: every reader
  that turns that list into column names stays correct.
- **FR-2** The prompt gains two lines after `rework_detected` and before
  `sentiment`. The eleven existing key lines and every other line are
  unchanged byte for byte. The two lines:

  ```
  - follows_completion_claim (bool): on a user turn only: the previous turn (the context above) is the agent stating that the requested work, or a named part of it, is finished, fixed or working.
  - completion_claim_contradicted (bool): only when follows_completion_claim is true: this turn says that work is not finished, not fixed or not working. false when this turn accepts the claim or moves on to something else. null when follows_completion_claim is not true.
  ```

- **FR-3** The parser reads the two keys the way it reads a yes/no label
  (true, false, or null for anything else) into a separate mapping of the
  turn's labels. A judge answer without the keys, as from a model that
  ignored them, parses as before with both null. No judge backend changes.

### Storage

- **FR-4** Two new tables, in one new DDL file, created if absent:
  - the judge's: one row per turn and rubric name, keyed like
    `heuristic_label` (`turn_id`, `rubric_name`), with the two labels as
    nullable booleans and `created_at`;
  - the person's: one row per turn and labeler, keyed like `human_label`
    (`session_ref`, `sequence_num`, `labeler`), with the same two columns
    and `created_at`.

  No existing table gains, loses or changes a column. The schema version
  becomes 16. A store at version 15 opens, gains the two tables and is
  stamped 16, with every existing row as it was; nothing is refused.
- **FR-5** The judge runner writes the judge's row in the same transaction
  as the turn's `heuristic_label` row, only when the answer parsed (`ok`),
  and replaces it when the turn is judged again under the same name. A
  failed or unparseable answer writes none and leaves an earlier one alone,
  as it leaves the nine labels.
- **FR-6** When a session is re-ingested, its rows in the judge's table are
  deleted with its `heuristic_label` rows, before its turns. Its rows in the
  person's table are kept, as `human_label` rows are.

### The human side

- **FR-7** `labels sample` writes the two names as columns after the nine,
  before `sentiment`. Nothing else about the sample changes.
- **FR-8** `labels import` reads the two cells with the rules of the nine
  (true, false, blank; anything else is the same error with the line number)
  and writes the person's row for the turn when at least one of the two is
  not blank.
- **FR-9 (nothing is deleted by a partly blank row)** A row of the CSV
  withdraws earlier answers only when **every** label cell of the row is
  blank: the nine, the two, `sentiment` and `interaction_quality`. Then both
  the `human_label` row and the person's claim row for that turn and labeler
  are deleted, and the turn is counted as withdrawn once. A row with only
  the two filled writes the claim row and leaves the `human_label` row as it
  is. A row with only some of the nine filled writes `human_label` as today
  and leaves the claim row as it is.
- **FR-10 (an older CSV)** When the CSV has neither of the two columns, the
  person's claim table is not read or written at all, also not by a wholly
  blank row. When it has one of the two and not the other, the import stops
  with an error naming the missing column, before writing anything.
- **FR-11** The import's result reports, beside its existing counts, how many
  claim rows were written.

### Agreement

- **FR-12** `agreement(a, b)` appends the two labels to `labels`, after the
  nine, each computed exactly as the nine are: pairs are turns both sources
  labelled non-null, `n`, raw agreement, Cohen's kappa (null when undefined),
  `a_true`, `b_true`, `sufficient` at `MIN_PAIRS`. `turns_a`, `turns_b` and
  `turns_shared` keep their meaning (turns with a `heuristic_label` or
  `human_label` row); a turn that has only a claim row from a source is
  still paired for the two labels.
- **FR-13** `labels runs` and `GET /api/judge/runs` are unchanged.

### The estimate and its line

- **FR-14 (counts)** For a judge run (a rubric name), over the user turns of
  that run whose `heuristic_label` row parsed:
  - `claims`: turns with `follows_completion_claim` true;
  - `decided`: of those, turns with `completion_claim_contradicted` not null;
  - `contradicted`: of those, turns with it true.

  A turn whose second label is true while the first is not true is in none
  of the three.
- **FR-15 (when there is an estimate)** The agreement report gains
  `completion_claims`. It has an estimate only when all of these hold: one
  of the two sources is a judge run and the other a person; `decided` of the
  judge run is at least `MIN_PAIRS`; and each of the two labels has at least
  `MIN_PAIRS` pairs in this comparison and a defined kappa. Then `rate` is
  `contradicted / decided`. Otherwise `rate` is null and `reasons` lists
  every condition that failed, each with its number and the number needed.
  The object always carries the judge run's three counts (null when neither
  source is a judge run), `min_pairs`, and `line`.
- **FR-16 (the line)** `line` is the one text every surface prints. With an
  estimate it has, in this order: that it is an estimate and of what; the
  judge run; `contradicted` of `decided` and the percentage with one
  decimal; the person; kappa and pairs of each label. Without one it starts
  "no estimate" and gives the reasons and no percentage. For example:

  ```
  estimate, interactive sessions: judge run heuristic-v1-claims marks 7 of 52 answered completion claims as contradicted (13.5%); agreement with human:you: claim kappa 0.71 over 48 turns, contradiction kappa 0.64 over 31 turns
  no estimate: not enough data (12 answered completion claims in judge run heuristic-v1-claims, 20 needed; 6 turns labelled by both for completion_claim_contradicted, 20 needed)
  no estimate: this compares two judge runs; a person's labels are needed
  ```

  No surface computes or prints a rate from the counts when `rate` is null.
  `labels agreement` prints the report as JSON as today, so the line is in
  it; the Judge quality card prints the line under its table. The two labels
  appear in the card's table through the existing loop over `labels`.

### The procedure and the documents

- **FR-17** `docs/session-analytics-cookbook.md` section 7.1 gains "How
  often did the agent say done when it was not?", with:
  1. the judge run under its own name, so the default run is not mixed with
     it: `analyze --rubric-name heuristic-v1-claims`, with `--limit` and
     `--judge` as the reader chooses;
  2. the sample over the turns that run labelled
     (`labels sample --n <N> --out <file> --only-labelled-by rubric:heuristic-v1-claims`),
     what to fill (the two columns, on user rows; the second only where the
     first is yes), and that the other columns may stay blank without
     deleting anything;
  3. `labels import <file> --labeler <name>` and
     `labels agreement human:<name> heuristic-v1-claims`;
  4. the cost, as far as the repository records it: one model call per turn
     with text; no charge with the local Ollama default; about 10 seconds a
     turn on the one remote setup the cookbook records (section 7.0); for a
     paid model the repository records no price, so the reader multiplies
     the turn count the pipeline page shows by their model's price for a
     prompt of about 3,000 characters;
  5. what to expect: only user turns that follow a claim give pairs for the
     second label, so a first sample is likely to end in "no estimate" for
     it; the answer is a larger sample, and the line says how many pairs
     there are.

  Every command shown is checked with `--help` or run against a temporary
  store in a test.
- **FR-18** The same section states the limits (see Constraints, "What the
  estimate is not"). `scripts/session_analytics/README.md` documents the two
  tables, `claim_labels`, schema version 16 and `completion_claims` in the
  agreement report. `CHANGELOG.md` gets one `[Unreleased]` entry that says
  this is the second of issue 649's two parts and that the number itself
  comes from the owner's run.

## Constraints

- **No model call** in the build, in a test or in planning. Tests use the
  canned judges the suite already has.
- **No migration and no recreate.** No `ALTER TABLE`, no new entry in the
  required-column or nullable-column lists, no step that rewrites existing
  rows. A test opens a version-15 store that holds judge results and human
  labels, and finds every row byte-equal after it is stamped 16.
- **A person's labels are never deleted except by a wholly blank row**
  (FR-9), and never by a CSV that lacks the columns (FR-10).
- **The owner's store is not opened** by the build or its tests, and the
  procedure of FR-17 is not run by anyone but the owner.
- **Reuse, no new surface.** No new page, route, command or card. The
  rubric file, the one prompt, the sample CSV, the import, the agreement
  report and the Judge quality card each gain the two labels.
- **The nine labels' data paths are not touched.** `bool_labels`,
  `LABEL_BOOL_NAMES`, the KPIs, the label distribution, the export, the
  session page, the records contract's Evaluations and the MCP tools neither
  read nor write the new labels.
- **What the estimate is not, and the documents say so:**
  - It sees the first 500 characters of the agent's turn and of the reply. A
    claim made later in a long message is not seen by the judge or by the
    person, so agreement can be high while claims are missed.
  - It counts only claims a person replied to, and only a contradiction in
    the next turn. A claim found false three turns later, or never answered,
    is not counted. A reply that wrongly says the work is not done is.
  - It is the judge's count. The agreement figures say how far a person
    agrees on a sample; they do not correct the count.
  - It is not comparable with part 1's counted rate, which has other checks
    and another unit (a phase).
- **Prompt change under the same rubric name.** Turns judged after this
  change under `heuristic-v1` were shown two more key lines than turns judged
  before. The documents say so and recommend a named run for any comparison.

## Key Entities

- **Claim labels**: `follows_completion_claim`, `completion_claim_contradicted`;
  yes, no, or blank.
- **Judge claim row**: (turn, rubric name) → the two labels.
- **Human claim row**: (session, sequence number, labeler) → the two labels.
- **Completion-claims report**: counts, `rate` or null, `reasons`, `line`.

## Success Criteria

- **SC-1** A version-15 store with judge results and human labels opens at
  version 16 with those rows unchanged and the two tables present and empty.
- **SC-2** A canned judge answer carrying the two keys is stored and read
  back; one without them stores the nine as before and both new labels null.
- **SC-3** Importing a CSV with only the two columns filled, over turns the
  labeler had labelled, leaves every one of that labeler's `human_label`
  rows unchanged. Importing a CSV without the two columns leaves every claim
  row unchanged.
- **SC-4** On a constructed store, `agreement` gives for each of the two
  labels the `n`, raw agreement and kappa a hand calculation gives, and the
  nine labels' figures are what they were before the change.
- **SC-5** The line carries a percentage in exactly the case FR-15 allows,
  and in each failing case starts "no estimate" and names the failed
  condition with both numbers; the three example lines of FR-16 are
  reproduced exactly from constructed data.
- **SC-6** Re-ingesting a session removes its judge claim rows and keeps its
  human claim rows.
- **SC-7** The Judge quality card prints the line, and prints no percentage
  for a report whose `rate` is null.
- **SC-8** Every command in the new cookbook section parses.

## Decisions taken without the owner

1. **Two labels, both on the user's turn** (see "Two labels, not one").
2. **New tables, not new columns.** The issue says "to the judge rubric and
   to `human_label`". The label is added to the rubric and to what a person
   can type; it is not a column of the `human_label` table, because that
   would force a recreate that loses typed labels.
3. **The rubric keeps its name `heuristic-v1`.** A new name would empty every
   page that reads the default run until the judge ran again.
4. **An estimate needs 20 decided claims and 20 pairs per label**, the
   threshold the agreement report already uses for "not evidence". Below it
   the rate is withheld, not greyed.
5. **No new sampling option.** A sample that draws only turns the judge
   marked as following a claim would give pairs faster and would hide the
   judge's misses on the first label. Left out; the procedure says to take a
   larger sample.
6. **The pull request closes issue 649.** The issue's proposed solution for
   this part asks for the label, the agreement computed as for the existing
   labels, and the figure reported as an estimate with the agreement beside
   it: the means. Parts 1 and 2 together provide what it lists. The first
   real estimate is the owner's to run; if the owner reads the issue as
   asking for that number, the keyword should come out before the merge.
