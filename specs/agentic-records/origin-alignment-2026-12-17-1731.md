# Origin alignment check — agentic-records (amended: the version moves past 0.1.0)

Date: 2026-12-17 17:31 EST. Supersedes
`origin-alignment-2026-12-08-0240.md`, whose coverage table and mismatch
list still stand. Checked against issue #583
(`origin/2026-12-07-issue-583.md`); the issue's body on GitHub still
matches that snapshot (no comments; closed by PR 585).

Origin: gosha70/code-copilot-team#583

Origin claim:
> "`CONTRACT_VERSION` follows semver. A minor version only adds optional
> fields; a major version is breaking." "The JSON Schemas carry the same
> version, and the package is tagged and released on its own
> (`agentic-records-v0.1.0`)." (issue #583, "Versioning")

Working claim:
> FR-2 no longer fixes the value at 0.1.0: `CONTRACT_VERSION`, 0.1.0 at the
> first release, is defined once, and every schema carries an
> `x-contract-version` equal to it. The FR-3 acceptance check still requires
> `CONTRACT_VERSION` to be assigned but no longer compares its value with
> the issue's draft. Version 0.1.1 changes no record, rule or schema field.

## What changed, and why now

| Where | Before | Now |
| --- | --- | --- |
| `spec.md` FR-2 | `CONTRACT_VERSION = "0.1.0"`, `"x-contract-version": "0.1.0"` | the version, 0.1.0 at the first release, equal in every place |
| `verification.yaml` FR-2 | the old statement and hash | regenerated; the other 28 entries are byte-identical |
| `verify/fr_map.json`, `verify/fr_check.py` | FR-3 compared `CONTRACT_VERSION`'s value with the draft | FR-3 requires the name, to any value; FR-2 checks the version |

`agentic-records` 0.1.0 reached PyPI without a description, and only a new
version can change what the project page shows. The issue's "Versioning"
section expects the version to move; FR-2 and FR-3 had fixed it at the first
release's value.

Mismatches:
  - none new. The six listed in the 2212 record are unchanged.

Verdict: aligned
Confidence: high
