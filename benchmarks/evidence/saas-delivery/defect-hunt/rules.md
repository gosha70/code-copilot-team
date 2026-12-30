# Defect hunt: rules (fixed before any testing)

Three teams implemented the same brief on the same starting project. Their versions are A, B and C in the
task's folder; `original` is the starting project. Labels are random and mean something else in every task.
You do not know who made which, and you must not try to find out: use nothing outside your task's folder,
`../../ctl` and `../../base/.venv` (installed libraries). Documents and tests were removed on purpose.

## The job
Find real defects in behaviour by attacking the running applications. Reading the code to get ideas is fine;
a finding counts only when a script shows it on a running version (or on its real code, run directly).

Look beyond the obvious: several processes and simultaneous requests, restarts, a slow, hostile or odd counterpart,
database failures, other time zones, large data, odd but legal input, permissions, migrations up and down with
data, resource use (connections, memory), regressions of what `original` does.

## Fair play
- **Every probe runs unchanged against A, B and C** (and `original` where it applies). An idea that came from reading one
  version is tried on all three. Report what each did, also when all pass or all fail.
- Spend the same attention on each. Do not stop at the first version that breaks.
- Do not change the versions' code.

## What counts
- **D1, breaks the brief:** quote the sentence that is violated.
- **D2, beyond the brief:** a competent owner would call it a bug (crash, data loss, leak, outage, regression). Say why.
- **Not a defect:** style, naming, missing docs or tests, a reasonable choice where the brief is silent. List such
  differences apart as "choices" if a user could notice them.
- Timing or concurrency findings must reproduce in 3 of 3 runs.
- An error in your probe is the first suspect: check it against a version or a case where the answer is known.

## Severity, by consequence and by how likely the trigger is in ordinary use
critical (data loss, security hole, outage; ordinary trigger), major (requirement fails in ordinary use), minor (fails only in an
unusual but legal situation), trivial (hardly anybody would notice).

## Hand in
- `probes/NN-name.py` (or .sh): one per idea, run as `python probes/NN-name.py` from the task's folder; it starts what it needs with
  `../../ctl` and prints one line per version, `A: PASS ...` or `A: FAIL ...`.  Keep each under about a minute.
- `findings.json`: a list of {"id","title","class":"D1|D2","brief_quote","trigger","expected","observed":{"A","B","C","original"},
  "fails":["A",...],"severity","likelihood","probe"} for every confirmed defect, also those that all three share.
- `coverage.md`: every probe in one table (probe, A, B, C), so that what passed is on record too, then the "choices",
  then what you could not test.
At the end stop your versions (`../../ctl stop V`).
