## US1: The api.similar contract, reviewed before code (S1)
<!-- milestone -->
<!-- This phase writes no code: api.py, cli.py and mcp_adapter/ are unchanged. It writes one section of docs/consumers.md, the contract US2 implements. -->
| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 1 | | `docs/consumers.md`: a new last section `## Any host: similar pages on request` with FR-001's first paragraph (unreleased; one existing page in, the hint's list out; a hint on request, never a check or alert) and `### The call and its result`: the signature, `SimilarResult`'s five fields and `as_dict()`'s keys in order, no score (FR-001, FR-002) | `docs/consumers.md` | build | [ ] |
| 2 | | `### The rule`: the one call to `discovery.similar_pages` with `exclude={rel}`; the claim on one wiki state; what is not claimed (the hint at propose time) and why; the copy's rule (the hint without P is a prefix of the lookup) and that P first is not a rule; the measurement's one difference (FR-003) | `docs/consumers.md` | build | [ ] |
| 3 | | `### Refusals and exit codes`: FR-004's table in its order (7, 7, 5, 4, 5; not computed and an unusable cache are results with exit 0); the mistyped switch at `WikiPaths` construction (FR-004) | `docs/consumers.md` | build | [ ] |
| 4 | | `### Edges` (FR-005, including the letter-case sentence) and `### What it reads and writes` (reads, the search cache only, no lock, no model, no logs; one page per call; not an alert) (FR-005, FR-006) | `docs/consumers.md` | build | [ ] |

## US2: The function and its tests (S1, S3)
| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 5 | | `api.py`, additions only (names added to the existing `discovery` and `review` import lines excepted): `SimilarResult` and `similar(page, paths)` beside `read_page`, per plan "Interfaces": `read_page`, the `_read_index` check with `find`'s message, one `similar_pages(paths, text, exclude=frozenset({rel}))`, `page_type` via `frontmatter_value`; warnings returned; no `paths.similar_pages`, no `_warn_advisory`, no `WikiLock`; the docstring of FR-008; `"SimilarResult"` and `"similar"` in `__all__` (FR-008) | `src/wiki_studio/api.py` | build | [ ] |
| 6 | [P] | `CHANGELOG.md` `[Unreleased]` → `### Added`: FR-009's entry after the existing ones; no version section, date or closing keyword (FR-009) | `CHANGELOG.md` | build | [ ] |
| 7 | | `tests/test_similar_lookup.py` (new; EGOGE header, unittest style, `tests.test_similar_pages` helpers, FTS5 skips as that file): FR-010's fixture and its five parity tests, the rule and the fixture-only claim kept in separate tests (FR-010) | `tests/test_similar_lookup.py` | build | [ ] |
| 8 | | Same file: FR-011's tests (never listed, no FTS5, ranking errors, refusals 5/7/4/5 with nothing written, edges, the switch, no write/lock/model, signature and exports) (FR-011) | `tests/test_similar_lookup.py` | build | [ ] |

## US3: The verb, the README and the capability (S2, S3, S4)
| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 9 | | `cli.py`: the `similar` subparser after `find` (`page`, `--json`, no other flag; FR-012's help), `SIMILAR_NONE_LINE`, `_do_similar` printing per FR-012, `"similar"` last in `_VERBS` and in the dispatch table, `similar` in the top-level description's verb list after `find` (FR-012) | `src/wiki_studio/cli.py` | build | [ ] |
| 10 | | `contract.py`: `CAPABILITY_SIMILAR_LOOKUP` after `CAPABILITY_HARNESS_GUIDANCE`, last in `CAPABILITIES`. `docs/knowledge-contract.md` 119: `similar-lookup`. `tests/test_info_contract.py`: the pinned capability and the `"similar-lookup"` resolver of FR-013 (FR-013) | `src/wiki_studio/contract.py`, `docs/knowledge-contract.md`, `tests/test_info_contract.py` | build | [ ] |
| 11 | | `README.md`: `### wiki-studio similar <page>` after the `find` section's closing paragraph per FR-014 (rule, noise, the letter-case sentence, the missed move-only ruling, 11 of 13 and 1 of 3 on development data with the report link, the one difference, not an alert, both forms, exit codes, a shell example); the `WIKI_STUDIO_SIMILAR_PAGES` row's clause. `CLAUDE.md`: `similar` in the `cli.py` layout line after `find`. `docs/consumers.md`: one sentence naming the verb. `CHANGELOG.md`: FR-014's sentence in the entry (FR-014) | `README.md`, `CLAUDE.md`, `docs/consumers.md`, `CHANGELOG.md` | build | [ ] |
| 12 | | `tests/test_similar_lookup.py`: FR-015's eleven CLI tests, `test_readme_similar_lines_parse` among them; `tests/test_cli_contract.py` `_VERBS` gains `"similar"` (FR-015) | `tests/test_similar_lookup.py`, `tests/test_cli_contract.py` | build | [ ] |

## US4: The MCP tool, ADR-0003 and the suite (S6)
<!-- Cut 3 (spec FR-024) removes this group whole: the tool, the ADR-0003 amendment and the suite change go together, or none of them lands. A session never builds part of this group. -->
| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 13 | | `mcp_adapter/config.py`: `TOOL_SIMILAR`, appended last to `TOOL_NAMES`; "nine tools" in the parser description. `mcp_adapter/tools.py`: "The nine MCP tools" in the module docstring, the import, the registry entry, `similar(self, path)` returning `api.similar(path, self.config.paths).as_dict()` with FR-016's docstring and no error handling. `mcp_adapter/trace.py`: the import, the `TOOL_RESULT_KEYS` entry, "nine" in the docstrings at 18 and 258 (FR-016, FR-017) | `src/wiki_studio/mcp_adapter/config.py`, `tools.py`, `trace.py` | build | [ ] |
| 14 | | `conformance/mcp/run.py`: `TOOL_SIMILAR` and `TOOL_NAMES` in the adapter's order; "the nine" at 530, 535, 894, 896, 897; `TOOL_SIMILAR: {"path": KNOWN_PAGE}` in the propose-only calls and "the eight work" at 707. No new case; `FORBIDDEN_PROPERTIES` unchanged (FR-017) | `conformance/mcp/run.py` | build | [ ] |
| 15 | | ADR-0003 amended in place per FR-018: the `- Amended:` header line, nine in the Surface paragraph, the `similar` bullet after `find` in the in-brief list; nothing else (FR-018) | `docs/adr/0003-optional-mcp-dependency-and-tool-contract.md` | build | [ ] |
| 16 | | `docs/mcp-adapter.md` per FR-019 (99, the table row after `read_page`, the Details bullet, 217, 220, 247-248, 290-292, 337 and the compatibility paragraph); `conformance/runs/README.md` (line 15's wording and the compatibility paragraph after line 28; nothing else in that directory); `README.md` MCP section (677-678, 700-707); `SECURITY.md` 95-97; `docs/consumers.md` one sentence naming the tool; `CHANGELOG.md` FR-019's sentence (FR-019) | `docs/mcp-adapter.md`, `conformance/runs/README.md`, `README.md`, `SECURITY.md`, `docs/consumers.md`, `CHANGELOG.md` | build | [ ] |
| 17 | | `tests/test_mcp_adapter.py`: the edits and the new tests of FR-020 (`TestSimilarTool`; the two `TestToolWrapper` tests). `tests/test_mcp_conformance.py`: the rename and `test_an_eight_tool_trace_fails_case_2` (FR-020) | `tests/test_mcp_adapter.py`, `tests/test_mcp_conformance.py` | build | [ ] |

## US5: The comment draft and the invariant audit (S5)
<!-- milestone -->
<!-- Under cut 1 (spec FR-024; its trigger comes after the run), task 18 may be rewritten by the main session after the merge. Task 19 always runs. -->
| # | [P] | Task | File(s) | Owner | Done |
|---|-----|------|---------|-------|------|
| 18 | [P] | `owner-texts/issue-121-final-comment.md` per FR-021: the HTML header (not posted by the build; the owner posts it before the merge; `{build_pr}` and `{date}`), the four cycles' figures, the limits, the lookup on each built surface, the four report links; no closing keyword (FR-021) | `specs/wiki-studio-similar-lookup-121/owner-texts/issue-121-final-comment.md` | build | [ ] |
| 19 | | The invariant audit per FR-022, against the run base: allowed paths; the untouched-files `git diff` empty; `api.py` removals only import lines; `contract.py` and `cli.py` only their additions; CHANGELOG additive; the eight/seven count; both closing-keyword greps (added lines, commit messages) find nothing. Any other path or finding is removed before the phase ends, or the run stops (FR-022) | — | build | [ ] |

## Final Verification

