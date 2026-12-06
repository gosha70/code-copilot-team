# S9 review rulings — a refused save, and what an edit changes

The review of PR 581 (S9) at `6da57d8` found one issue to fix before merge,
two nits, and a note on the CCT home. The owner ruled on all four on
2026-12-06.

## The issue: every refused save read as "the catalog changed"

`cct llm edit` exits 3 in two cases:

- the catalog changed since the hash the edit was made against;
- the file cannot be replaced, a symlinked catalog for one.

The Studio API answered both with 409. The page then replaced the command's
message with "The catalog changed since this page read it. Reload, and make
the edit again." So a user whose catalog is a symlink would be told to
reload, forever.

The owner: "Show the CLI's message". For a 409, the page now shows the
command line's own refusal. The command and the API are unchanged.

## Nit 1: editing a model changes a target's launch identity without saying so

The owner: "Say it at edit time". When an edit changes a target's launch
identity or its options, it names each such target, on its harness, and what
changed:

- its test no longer applies;
- with a changed launch identity, its stamped sessions refuse to resume.

`cct llm edit` prints this, its `--json` gives it as `affected`, and Studio
shows it after a save.

## Nit 2: each page load runs three `cct` commands, each asking every harness for its version

The owner: "Leave it". The page does not poll, so the cost is per load and
per save.

## The note: a shared CCT_HOME

The first edit makes the CCT home private (0700), which locks other people
out of a `CCT_HOME` they share. The owner: "Add a sentence" to the guide's
0700 note.
