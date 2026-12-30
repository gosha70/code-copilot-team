# Blind defect hunt on the small run: result

The key was opened after the ratings were committed (`ratings.md`, commit `06c1d00`). It is in `key.json`. `probes/`
holds every probe, what passed (`coverage.md` per task) and the two scripts that rebuild and run the versions.

## Counted defects per arm, six tasks, one attempt each

| | `plain` | `plain-recheck` | `cct` |
|---|---|---|---|
| Major | 1 | 0 | 1 |
| Minor | 3 | 4 | 3 |
| Trivial | 2 | 3 | 1 |
| All | 6 | 7 | 5 |
| Time for these tasks | 19.9 min | 29.0 min | 111.8 min |

The time is the report's. For `cct` it includes 8.0 minutes between its sessions.
The one major defect (#7) is the same in `plain` and `cct`. With #7 rated minor, those two have no major and four
minor defects each.

| # | Defect | Final rating | `plain` | `plain-recheck` | `cct` |
|---|---|---|---|---|---|
| 2 | T9: about 70 exports at once on one server process stall it for 30 s | minor | | | has it |
| 3 | T8: a frozen server blocks logins on others | minor | has it | | has it |
| 4 | T8: lock an hour off around a clock change | minor | has it | has it | |
| 7 | T4: no start with an address that is not http, webhook off | major | has it | | has it |
| 8 | T4: retry pause grows to 9 s | minor | | has it | |
| 9 | T4: the receiver's cookies are sent back | minor | | has it | has it |
| 10 | T7: very large list page answers 500 | minor | | has it | |
| 11 | T7: wrong mark in a list while access is taken away | trivial | | has it | |
| 12 | T8: account deleted during its own login | trivial | has it | | has it |
| 13 | T4: malformed redirect tried 3 times | trivial | has it | has it | |
| 14 | T4: address with a stray space | trivial | | has it | |
| 15 | T4: retry after 6 s after an unfinished answer | minor | has it | | |

Credits for avoiding a defect of the starting project: #1 (security) `plain` and `cct`; #5 and #6 `plain-recheck`.
Eight more defects are in all three.

**#2 in full.** With the four server processes that the project deploys, 200 exports at once passed in all three versions, and
300 failed in the version of `cct` only. The starting project has the same weakness: on one process its own list fails
at 100 at once. `cct` reaches the limit sooner than the other two.

## Where the twelve come from

Four of the six tasks: T4 has six, T8 three, T7 two and T9 one. T1 and T10 have none that is counted. Half of the
comparison therefore rests on T4, where the version of `cct` is the unfinished one. Without T4 the arms have the same:

| Without T4 | `plain` | `plain-recheck` | `cct` |
|---|---|---|---|
| Minor | 2 | 2 | 2 |
| Trivial | 1 | 1 | 1 |

## A rating questioned after the key was opened

The reviewer who had proposed "major" for #7 did so from a one-line description. Having read in `ratings.md` that the
application starts with a valid address and no secret, they would now call it minor. The rating that was fixed before
the key was opened stays in the tables. It makes no difference between `plain` and `cct`, which both have #7.

## What this shows, and what it does not

- No arm is clearly safer than another on these tasks. The differences in the counts are too small for a ranking.
- One attempt per task and arm says which defects these versions have, not how often an arm makes them.
- The tasks are small and fully specified. Nothing here is about vague briefs, several changes in a row or work that
  is interrupted.
- The `cct` version of T4 comes from the attempt that stopped before it was finished, and is counted as it stood. Two of
  the five defects of `cct` are from there.
- #4 and #13 had been shown to the owner before the hunt and were not blind for them. They are also the only two
  counted defects that `cct` alone avoids, so that first look gave too good a picture of it.
- The testers are AI agents. No person has used the versions yet.
