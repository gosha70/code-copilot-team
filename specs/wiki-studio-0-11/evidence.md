# Evidence: wiki-studio 0.11.0 contract (FR-9)

Run on 2026-12-22 in the feature worktree (`<worktree>` below), on branch
`chore/620-wiki-studio-0.11.0`, with `LC_ALL=en_US.UTF-8` and a throwaway
`HOME` from `mktemp -d` for every command that reads `HOME`. Output is cut
to the relevant lines; nothing else was changed.

## Interpreter

The repository `.venv` that the launcher runs:

```
$ .venv/bin/python --version
Python 3.13.2
```

The build host has Python 3.11.3 and 3.13.2. **Python 3.12 was not
available on the build host**; it is covered by CI, where
`.github/workflows/wiki-ingest-tests.yml` runs the wiki suites on 3.11,
3.12 and 3.13.

## 1. Provenance (procedure step 1)

```
$ curl -s https://pypi.org/pypi/wiki-studio/0.11.0/json | python3 -c 'import json,sys; [print(u["filename"], u["digests"]["sha256"]) for u in json.load(sys.stdin)["urls"]]'
wiki_studio-0.11.0-py3-none-any.whl 50674a11cb63e2abf413f5230475bc0fb4c6801d7bae3b724f143d90016f66df
wiki_studio-0.11.0.tar.gz 7bb8f75c637f574c3418cdcf8a20336c44486f4edf8c9d548b75c6b59509c7dc

$ git ls-remote https://github.com/gosha70/wiki-studio 'refs/tags/v0.11.0^{}'
b69e1e313959e6fbaaba2553944f973aa3e10aa6	refs/tags/v0.11.0^{}
```

Both values match the spec's table and `scripts/wiki-requirements.txt`
(wheel hash on the `--hash=sha256:` line, commit in the provenance comment).

## 2. Install

```
$ bash scripts/setup-wiki.sh --require
[..]   wiki-studio 0.11.0 reported present in <worktree>/.venv — reinstalling the locked wheel to prove the bytes
[done] wiki-studio 0.11.0 ready in <worktree>/.venv — run: <worktree>/scripts/wiki --version
(exit 0)

$ bash scripts/setup-wiki.sh
[done] wiki-studio 0.11.0 ready in <worktree>/.venv — run: <worktree>/scripts/wiki --version
(exit 0)

$ ./scripts/wiki --version
0.11.0

$ .venv/bin/wiki-studio --version
0.11.0
```

## 3. `cct doctor` Wiki rows

```
$ bash scripts/cct doctor --no-network
Wiki
  ✓ wiki-studio  — 0.11.0 in <worktree>/.venv/bin/python
  ✓ schema  — project schema, fingerprint 4313b33956bf… matches the pin (knowledge/wiki/schema/POLICY.md)
  ✓ manifest  — mode legacy (missing)
```

The full new fingerprint is
`4313b33956bfbf69891f0adb85c87ac617c85a1ba60b599a6319966a5d83344c`
(`tests/fixtures/wiki-schema/fingerprint.txt`). At `77bbb4c` it was
`db33e49453ac9bdb3a0bb50a37f91fb9b8d79adf41c1a6082382f2c88ead05a1`.

## 4. The five suites of step 5

The Claude Code adapter was installed into the throwaway `HOME`
(`bash adapters/claude-code/setup.sh`) before `test-shared-structure.sh`,
as `sync-check` does. Each suite exited 0.

| Suite | Result |
|---|---|
| `bash tests/test-wiki-launcher.sh` | 24 passed, 0 failed |
| `bash tests/test-wiki-schema.sh` | 20 passed, 0 failed |
| `bash tests/test-wiki-ingest.sh` | 42 passed, 0 failed |
| `bash tests/test-wiki-setup.sh` | 54 passed, 0 failed |
| `bash tests/test-shared-structure.sh` | 937 passed, 0 failed |

## 5. Lint

```
$ ./scripts/wiki lint
linted 23 pages, 0 violations

audit-format: clean.
(exit 0)
```

## 6. The new verbs, run read-only

`git status --porcelain --ignored` was the same before and after the
`lint`, `similar`, `findings`, `nightly` and `bogus` runs below.

```
$ ./scripts/wiki similar workflows/promote-lesson-to-wiki.md
1. workflows/run-wiki-ingest.md  Run the Wiki Ingest Pipeline
2. workflows/origin-alignment.md  Run the Origin-Alignment Gate
3. workflows/doc-coverage-audit.md  30-Day Doc Coverage Audit
(exit 0)
```

The page argument is a path inside the wiki directory: the same command
with `knowledge/wiki/workflows/promote-lesson-to-wiki.md` printed
`error: page not found: knowledge/wiki/knowledge/wiki/workflows/promote-lesson-to-wiki.md`
and exited 5.

```
$ ./scripts/wiki findings
findings: 61 across 21 pages (weak-orphan 7, unapproved 21, no-page-id 21, source-revision-changed 12)
revision check: on (1 of 1 repositories used); 24 sources checked, 1 not checked
(exit 0)
```

Count by kind: weak-orphan 7, unapproved 21, no-page-id 21,
source-revision-changed 12, source-not-at-revision 0. Acting on these
findings is out of scope (spec, "Out of scope").

```
$ ./scripts/wiki nightly
# wiki-studio nightly report
- Package version: 0.11.0
- Drafting: off (no --backend)
- Revision check: on (1 of 1 repositories used); 24 sources checked, 1 not checked
## Lint
clean
## Findings
Counts: weak-orphan 7, unapproved 21, no-page-id 21, source-revision-changed 12
(exit 0)
```

## 7. `WIKI_STUDIO_SIMILAR_PAGES`

```
$ WIKI_STUDIO_SIMILAR_PAGES=bogus ./scripts/wiki lint
error: WIKI_STUDIO_SIMILAR_PAGES must be 'on' or 'off', got 'bogus'
(exit 1)

$ WIKI_STUDIO_SIMILAR_PAGES=bogus ./scripts/wiki --version
0.11.0
(exit 0)

$ WIKI_STUDIO_SIMILAR_PAGES=off ./scripts/wiki lint
linted 23 pages, 0 violations

audit-format: clean.
(exit 0)
```

## 8. The other commands the CHANGELOG entry shows

`propose` was not run against this repository's wiki, since it writes a
proposal directory; its help text, from the installed 0.11.0 wheel, states
the `similar:` hint and the switch that the CHANGELOG entry repeats:

```
$ ./scripts/wiki propose --help
... Each new page's most similar existing pages of its
type are printed to stderr as 'similar:' lines, a hint only
(WIKI_STUDIO_SIMILAR_PAGES=off turns them off). ...
```

The remaining statements of the entry (up to five pages, no exit code
change, the two `findings` kinds, a shallow clone skipped, `nightly`
drafting only with `--backend` and never promoting or approving) were
checked against wiki-studio's `CHANGELOG.md` at tag `v0.11.0`, sections
0.11.0 and 0.10.0.

```
$ bash scripts/setup.sh --help
Usage: scripts/setup.sh [--tool ...] [--all] [--sync] [project-dir]
(exit 0)

$ .venv/bin/python -m pip install --dry-run --ignore-installed --no-cache-dir --disable-pip-version-check 'wiki-studio==0.11.0'
Collecting wiki-studio==0.11.0
Would install wiki-studio-0.11.0
(exit 0)
```
