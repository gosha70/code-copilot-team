# Validation records of the ten tasks

One record per task, made by the `validate` command of the
`saas-delivery` adapter in the isolated machine, and signed by the owner on
2026-12-28. No agent under test was run for them. Spec:
`specs/saas-delivery-benchmark/spec.md`, FR-12.

| What a valid record says | All ten together |
|---|---|
| The reference solution passes every check | 10 of 10 |
| The untouched starting project fails every check of a new behaviour, and passes every check of today's | 10 of 10 |
| Each deliberately wrong solution fails at least one check | 38 of 38 |
| Three runs of every check agree | 212 checks |

A record names a check by number, requirement and category only. What the
tasks ask for and what the checks look for stay private until the report: the
repository is public, and an agent under test could read it. The hashes in
`specs/saas-delivery-benchmark/commitments.md` are of the same files, so that
a change after today can be noticed.

Also done before the signature, and not in the records:

- For each task a second right solution, built differently, passed the checks.
  Two more for T8, stricter than the brief asks, passed too.
- A model from another provider read every brief beside its check list, looking
  for checks that do not follow from the brief (FR-12), and read the nine
  tasks that changed afterwards once more; T10's brief got one more
  clarification after that. Each doubt was compared with the check's code.
- An outside review of the briefs and check lists led to changes in nine tasks.

What the checks are known not to show is written down with the tasks and goes
into the report's limits.

A paid stage cannot be prepared without these records: they must be valid, of
the present files, signed, and with the look at the starting project's newest
public version filled in. That look is repeated on the day a stage's manifest
is frozen.
