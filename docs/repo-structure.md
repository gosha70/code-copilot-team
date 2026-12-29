# Repo Structure

Where everything lives in this repository, for contributors. What each directory is for, and which files are generated.

```
code-copilot-team/
├── shared/                              ← Single source of truth
│   ├── skills/                          24 skills (SKILL.md format, open Agent Skills spec)
│   ├── docs/                            8 tool-agnostic reference docs
│   ├── review/                          Independent-reviewer sources (CODE_REVIEW.md, loader, project-config template)
│   ├── llm/compat-rules.json            The LLM compatibility rule table: protocols, quirks, capabilities per harness (#400)
│   ├── templates/                       11 stacks × PROJECT.md + commands/
│   ├── templates/sdd/                   10 SDD templates (spec, plan, tasks, automation, collaboration, lessons-learned, pitch, hill-chart, cycle-retro, cooldown-report), plus validate-pitch.sh
│   └── templates/provider-profile-template.toml  Peer provider profile seed
├── specs/                               ← SDD artifacts per feature (versioned)
│   └── <feature-id>/                    plan.md, spec.md, tasks.md, lessons-learned.md
├── knowledge/                           ← Project knowledge layer (curated wiki + raw notes)
│   ├── README.md                        Wiki usage guide (read this first)
│   ├── raw/                             Unedited candidate material
│   └── wiki/                            Curated, cited, agent-maintainable pages
├── benchmarks/                          ← Benchmark harness (start at benchmarks/README.md)
│   ├── README.md                        Harness guide + CLI reference
│   ├── adapters/                        aider-polyglot, swe-bench-verified, bigcodebench, saas-delivery, stub, …
│   ├── presets/                         Curated compare-configs for ./scripts/bench
│   └── calibration/                     Judge rubrics + calibration corpora/labels
├── adapters/
│   ├── claude-code/                     agents, hooks, commands, settings, setup.sh, plugin/ (generated)
│   ├── codex/                           bin/codex-code, AGENTS.md, config.toml, 5 skills, setup.sh
│   ├── cursor/                          .cursor/rules/*.mdc, setup.sh
│   ├── github-copilot/                  .github/copilot-instructions.md, instructions/, setup.sh
│   ├── windsurf/                        .windsurf/rules/rules.md, setup.sh
│   ├── aider/                           CONVENTIONS.md, setup.sh
│   └── pi/                              bin/pi-code, runtime/, resources/, docs/, setup.sh
├── packages/
│   ├── agentic-records/                 Versioned record contract (#583): records, protocols, vocabularies, schemas, conformance kit, a worked example; its own tests; stdlib only
│   └── vscode-review-companion/         VS Code extension (#532): opens a run's review page, spec, evidence and changed files from the editor; plain JavaScript, no runtime dependency; unit tests and an in-editor test
├── scripts/
│   ├── cct                              The `cct` CLI: start, init, templates, sync, build, permissions, playwright, features, list, routing, refresh, doctor, config, home, llm, harness
│   ├── generate.sh                      Builds adapter configs from shared/
│   ├── session-analytics                Session Analytics launcher (CLI, Studio, MCP); code in session_analytics/
│   ├── bench                            Terse benchmark comparison driver (wraps benchmark)
│   ├── benchmark                        Benchmark harness CLI (run, compare, judge, calibrate, report)
│   ├── wiki                             Wiki launcher: runs the .venv's wiki-studio 0.11.0 (ingest, promote, query, lint, audit-flush)
│   ├── wiki-ingest                      Alias: wiki ingest --legacy-single-source
│   ├── validate-spec.sh                 SDD spec validator (CI + local)
│   ├── pre-pr-check.sh                  Pre-PR close-keyword audit gate
│   ├── harness-probe.sh                 The harness refinement pilot's probe: `check`, `run` and `decide` one candidate skill edit against master with `claude plugin eval` (#550)
│   ├── peer-review-runner.sh            Peer review execution engine
│   ├── auto-build-isolated.sh           cct build isolation entry: own Git clone + fixed harness snapshot, fail-closed preflight (#671 Part A)
│   ├── auto-build-loop.sh               Autonomous build driver (advisory|pr|merge; unattended policy core)
│   ├── auto-build-note.sh               `cct run note`: one note into a running build's guidance inbox (#575)
│   ├── providers-health.sh              Peer provider availability diagnostics
│   ├── cct-home.sh                      `cct home [show|migrate]`: the one mover between the legacy home and ~/.cct (#411)
│   ├── lib/cct-home.sh                  The CCT home resolver, ${CCT_HOME:-~/.cct}, and what is unmigrated in the old home (#411, #594)
│   ├── llm-cli.sh                       `cct llm list|show|validate|compatibility|sessions|test` and `cct harness explain`: the LLM catalog's views and its probe, `--json` (#479, #400)
│   ├── lib/run-report.sh                The report of an auto-build run, rendered from its ledger (#570)
│   ├── lib/run-guidance.sh              The guidance inbox of an auto-build run: listing, refusals, the advice block (#575)
│   ├── lib/llm-catalog.sh               The LLM catalog ${CCT_HOME:-~/.cct}/llms.toml: parse, validate, resolve a `--llm` target (#479)
│   ├── lib/llm-adapters/claude-code.sh  What a catalog binding sets and removes in a Claude Code launch (#479)
│   ├── lib/llm-resolve.sh               The one resolver for a `--llm` target: the LaunchPlan and its three digests (#400)
│   ├── lib/llm-compat.sh                A target's compatibility state from the rule table, the harness and the test records (#400)
│   ├── lib/llm-sessions.sh              The stamp of a --llm session and the rules for resuming one (#400)
│   ├── lib/llm-probe.sh                 `cct llm test`'s probe: a target's per-capability matrix, from a canary run under the watchdog (#400)
│   ├── lib/cct-canary.sh                The canary primitives the routing probe and the LLM probe share (#400)
│   ├── lib/cct-statefile.sh             Private, locked, atomic writes for the records CCT keeps in the user home (#400)
│   ├── lib/cct-toml.sh                  The constrained-TOML line lexer shared by routing.toml and llms.toml (#479)
│   ├── lib/cct-endpoint.sh              The endpoint origin sanitizer and base-URL rule, shared by routing and the LLM catalog (#479)
│   ├── setup-reviewer.sh                Copilot independent-reviewer installer (Codex first)
│   ├── setup-wiki.sh                    Managed wiki-studio install into .venv from the hashed lock (#384)
│   ├── wiki-requirements.txt            wiki-studio==0.11.0 hash lock + provenance (#384)
│   ├── lib/wiki_env.sh                  One resolver for the wiki venv, interpreter range and state (#384)
│   └── setup.sh                         Unified install entry point
├── tests/
│   ├── test-hooks.sh                    205 hook tests
│   ├── test-generate.sh                 341 generation + adapter tests
│   ├── test-shared-structure.sh         943 structure + content tests
│   ├── test-sync.sh                     164 sync + init metadata tests
│   ├── test-litellm-proxy-deps.sh       13 benchmark proxy pin tests (+11 with --online)
│   ├── test-coverage-parse.sh           46 coverage parser + safety tests
│   ├── test-verification-spec.sh      151 verification-spec tests
│   ├── test-automation-config.sh      228 automation-config tests
│   ├── test-verification-preset.sh      43 preset resolution tests
│   ├── test-peer-review.sh            121 peer-review runner tests
│   ├── test-review-loop.sh           313 review loop integration tests
│   ├── test-setup-reviewer.sh           43 copilot reviewer installer tests
│   ├── test-auto-build-loop.sh        2748 auto-build driver tests
│   ├── test-ui-harness.sh              460 visual-harness contract tests
│   ├── test-routing-config.sh         379 execution-profile registry + result + cli tests, profiles that name an LLM catalog target (#400)
│   ├── test-routing-failover.sh       302 circuit + action + selection + supervisor + identity tests (#251 B), profiles that name an LLM catalog target (#400)
│   ├── test-routing-tasks.sh          160 task metadata + floor + task-addressed explain tests (#254 C)
│   ├── test-routing-packet.sh         120 immutable delegation-packet tests (#254 C T2)
│   ├── test-routing-delegation.sh     398 route-class + packet execution + reconciliation tests (#254 C T3-T5), profiles that name an LLM catalog target (#400)
│   ├── test-routing-recovery.sh       426 probe-state + timing + probe + tick-wake tests (#257 D)
│   ├── test-pre-pr-check.sh           46 close-keyword audit + base resolution tests (#408, #608)
│   ├── test-harness-probe.sh          326 harness refinement pilot tests (#550)
│   ├── test-github-hardening.sh       14 hardening audit tests (classic + ruleset sources)
│   ├── test-cct-home.sh               371 home resolver + `cct home` tests (#411)
│   ├── test-llm-catalog.sh            153 LLM catalog, project policy + `cct llm` tests (#479, #400)
│   ├── test-llm-launch.sh             428 `claude-code --llm` launch, stamp, resume and gate tests (#479, #400)
│   ├── test-llm-cli.sh                245 `cct llm show`, `cct llm sessions`, `cct llm test`, `cct llm edit`, `cct harness explain` and `--json` tests (#400)
│   ├── test-cct-statefile.sh          64 state-file tests: modes, locks, killed and concurrent writers (#400)
│   ├── test-llm-compat.sh             84 compatibility state, record, `cct llm compatibility` and doctor tests (#400)
│   ├── test-llm-codex.sh              169 Codex on the catalog: `codex-code --llm`, stamps matched to Codex's sessions, `cct llm test --harness codex` (#400)
│   ├── test-llm-pi.sh                 123 Pi on the catalog: `pi-code --llm` through a one-launch extension, stamps keyed by the launcher's session id, `cct llm test --harness pi` (#400)
│   ├── test-llm-kiro.sh               78 Kiro on the catalog: `kiro-code --llm` with Kiro's own models, stamps matched to Kiro's sessions, `cct llm test --harness kiro` (#400)
│   ├── test-wiki-setup.sh             54 managed wiki-studio install tests (#384)
│   ├── test-wiki-launcher.sh          24 provenance-bound wiki launcher + alias tests (#384)
│   ├── test-wiki-schema.sh            20 schema reconciliation + fingerprint tests (needs the managed .venv; #384)
│   ├── test-wiki-ingest.sh            42 five-verb wiki contract tests (needs the managed .venv; #384)
│   └── test-claude-code-launcher.sh   65 branded-launcher + cct shim + gateway notice + `cct harness start|exec` + any-terminal session backend tests (#195, #410, #399, #400)
├── claude_code/                         Backward-compat wrapper → adapters/claude-code/
├── studio/                              Harness Studio (Next.js UI over the local API)
├── .github/workflows/sync-check.yml     CI: adapter drift + full gate verification
├── .github/workflows/codeql.yml         CI: CodeQL advanced setup — runs on fork PRs, one `CodeQL` check
├── .github/workflows/review-gate.yml    `reviewed` label → required status `External review on record` on the PR head
├── .github/workflows/publish-agentic-records.yml  an `agentic-records-v*` GitHub release → its wheel uploaded to PyPI unchanged
├── .github/workflows/vscode-companion.yml  CI: the VS Code extension's type check, unit tests and package; the in-editor test is skipped there (no VS Code on the runner)
├── README.md
├── CONTRIBUTING.md
└── LICENSE
```

Rule content is written once in `shared/` and adapted per tool via `scripts/generate.sh`. Generated adapter configs are committed to the repo. CI verifies they never drift.
