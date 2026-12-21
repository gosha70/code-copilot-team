---
feature_id: llm-catalog
spec_mode: full
status: approved
date: 2026-11-10
issue: "#400"
origin:
  issue: "#400"
  urls:
    - https://github.com/gosha70/code-copilot-team/issues/400
    - https://code.claude.com/docs/en/llm-gateway
    - https://developers.openai.com/codex/config-reference
    - https://github.com/earendil-works/pi/blob/main/packages/coding-agent/docs/models.md
    - https://kiro.dev/docs/cli/headless/
    - https://github.com/gosha70/code-copilot-team/issues/479
  transcripts:
    - specs/llm-catalog/origin/2026-11-10-issue-400-origin.md
    - specs/llm-catalog/origin/2026-11-19-launch-first-ruling.md
    - specs/llm-catalog/origin/2026-11-25-s4-rulings.md
    - specs/llm-catalog/origin/2026-11-26-s3-rulings.md
    - specs/llm-catalog/origin/2026-11-30-s6-rulings.md
    - specs/llm-catalog/origin/2026-12-01-s7-rulings.md
    - specs/llm-catalog/origin/2026-12-02-s8-rulings.md
    - specs/llm-catalog/origin/2026-12-03-s6-recheck-rulings.md
    - specs/llm-catalog/origin/2026-12-03-s9-rulings.md
    - specs/llm-catalog/origin/2026-12-03-s10-rulings.md
    - specs/llm-catalog/origin/2026-12-04-s7-review-rulings.md
    - specs/llm-catalog/origin/2026-12-05-s8-review-rulings.md
    - specs/llm-catalog/origin/2026-12-06-s9-review-rulings.md
    - specs/llm-catalog/origin/2026-12-06-s10-review-rulings.md
---

# Spec: harness-agnostic LLM catalog and per-launch `--llm` selection

Revision 7 (2026-11-19, the owner's launch-first ruling, #479): the
Claude Code launch is built before the rest of slice A. The new section
"Launch-first slice" says what that slice implements, what it defers,
and where it departs from the text below; everything else stands as
approved and governs the later slices.

Revision 6 (2026-11-10, after the fifth review): a selected launch
clears competing credential, base-URL, header and provider-switch
variables (FR-30); resume refuses identity changes and reports tuning
changes; generated commands target bash and zsh and refuse paths that
need `$'…'` quoting; stale locks reclaimed by pid only on the writing
host; "adapter not implemented" applies only with `--llm`.

Revision 5 (2026-11-10, after the fourth review): `cct llm test` is the
controlled probe path, so the first record can exist; three digests
(provenance, launch identity, evidence) with resume enforcement on
launch identity only; API providers use `env` or `none`, managed
providers `native`; endpoint identity hashed read-only, credential
values child-side only; stamps carry the origin and the opaque launch
identity, no path hash; managed-harness evidence contract for Kiro;
slice A ships the plan schema and "adapter not implemented" refusals,
adapters follow their captures; typed-command quoting, probe watchdog,
stale-lock recovery and `cct llm sessions` specified.

Revision 4 (2026-11-10, after the third review): `path_sha256` is its
own field so the stamped `origin` keeps the grammar `routing-result.sh`
validates; the hash is identity, not secrecy; D11's later ruling is a
recorded spec amendment.

Revision 3 (2026-11-10, after two bundle reviews): capability-matrix
probe with conclusive and attempt evidence and negative controls;
`--continue` keeps native behaviour and refuses `--llm`;
`credential_mode`; explicit bindings only; execution digest beside the
catalog digest, credential values excluded; one endpoint sanitizer
(origin plus path hash); Pi overlay decided by capture; Kiro
managed-model launcher in scope; state-file handling contract;
slice-specific decisions deferred to their captures.

## Why

CCT describes providers and models in three places that mean three
different things: the reviewer profile (`providers.toml`, command
templates for peer review), the routing registry (`routing.toml`,
execution profiles that bundle a connection with failover policy), and
each harness's own configuration (Claude Code environment variables,
Codex `model_providers`, Pi `models.json`). None of them lets a user
configure a named LLM target once and pick it when starting a harness.
Today that selection is done with global environment variables, which
leak into every session, change the harness's defaults, and put
credentials into shell history and multiplexer commands.

The issue asks for one user-level catalog of named targets, an optional
`--llm <id>` on every launcher, harness-specific launch adapters that
keep secrets out of argv and logs, a compatibility state decided
before the harness starts, and session stamps so a resumed session
cannot silently change model identity. When `--llm` is omitted nothing
changes.

The repository already holds the pieces: the routing library's
constrained-TOML grammar and credential-by-name boundary, the
supervisor's child-only environment wiring and secret scrub, the
routing probe's "real inference plus tool-call canary" contract, the
routing identity digest that binds the resolved endpoint, and a
launcher comment from #399 that defers applying gateway-compatibility
variables to exactly this selector. This spec composes them under a
new catalog that owns connection and model identity, and leaves
routing to own execution policy.

## Slicing (D1)

The issue's delivery plan has seven increments. The repository rule is
that a merged PR fully addresses its issue, so each increment ships
against its own issue and #400 stays open as the umbrella until every
increment, Kiro and Studio included, has landed; the PR for G closes
#400 only after A–F are merged. This bundle specifies the whole
feature so later slices build on settled contracts; `tasks.md`
details slices A and B and outlines C–G, each of which gets its own
task rows when its issue opens.

## Launch-first slice (#479, ruled 2026-11-19)

**Ruling.** On 2026-11-19 a shell startup file that exported one
provider's variables routed every Claude Code session on the owner's
machine to that provider (origin record
`origin/2026-11-19-launch-first-ruling.md`). The owner ruled that the
launch is built first: `--llm` for Claude Code, `cct llm list` and
`validate`, and the catalog file, ahead of slice A's remaining
infrastructure. This re-cuts slices A and B; it does not change what
the finished feature is. The slice ships against #479, "Part of #400".
This section is the one normative statement of the slice; where it and
the text below disagree, this section governs #479 and the text below
governs the slices that follow.

**Implemented by #479.**

| Requirement | In this slice |
|---|---|
| FR-1 file and location | As written: `${CCT_HOME:-~/.cct}/llms.toml`, four tables, `schema_version = 1`. |
| FR-2 entities | Providers, endpoints, llms and bindings with the keys listed, except: `data_policy` is refused by name until routing consumes it (G), and a binding's `harness` must be `claude-code` until the other launchers exist (C–E). |
| FR-3 grammar, D4 | As written. The lexer is `scripts/lib/cct-toml.sh`, extracted from `routing-config.sh` in its own commit with the routing suite unchanged at 365. |
| FR-4 credentials are references | As written. `credential_env` is a name; a credential's value is read only by the process about to exec `claude`. |
| FR-5 validation | As written for the entities above. A refused value is quoted back unless it is credential-shaped. |
| FR-6 commands | `cct llm list` and `cct llm validate [file]` only. |
| FR-7 redaction | An endpoint is printed as its origin only. The sanitizer is `scripts/lib/cct-endpoint.sh`, moved from the supervisor as FR-7 specifies; digests are not built. |
| FR-8 resolution | As written: `<llm>` or `<llm>@<binding>`, explicit bindings only. |
| FR-10 child-side resolution | As written. A typed command carries the launcher, `--llm <target>` and Claude Code's own flags; the launcher re-run in the pane (`CCT_LLM_CHILD=1`) resolves and reads the credential there. A control character in the project path, the launcher's own path or a forwarded flag is refused before typing; printable non-ASCII is typed in whatever form `%q` writes it (departure 14; owner, 2026-11-20). A launch from inside a pane types nothing and is not checked. |
| FR-11 native behaviour preserved | As written. Verified against master's launcher: output, typed command, and the argv and environment a stub `claude` receives are identical in seven launches without `--llm`. |
| FR-12 refusal before launch | The static refusals: unknown target, `unsupported`, `unavailable`, an invalid or missing catalog. Exit 3. |
| FR-20 Claude Code adapter | With the departures below. |
| FR-30 competing variables cleared | With the departures below. |

**Deferred, unchanged.** FR-9's digests; FR-12's probe-based states and
`--allow-unverified`; FR-13 to FR-16 (compatibility records, rule table
as data, `cct llm test`, `compatibility`); FR-17 to FR-19 (session
stamps, resume rules, `cct llm sessions`); `cct harness explain`;
`--json` and its schema; FR-21 to FR-23 (Codex, Pi, Kiro); FR-24
(project policy); FR-25 (routing); FR-26 (Studio, `cct harness`);
FR-28's doctor section; FR-29 (state files, none are written yet).

**Departures from the text below.** Each is a choice #479 had to make;
the owner's ruling covers building launch first and a native Anthropic
target, and the rest are put to the owner with the PR.

1. **Unverified targets launch, with a notice (D7).** D7 refuses an
   `unverified` launch and makes `cct llm test` the way to the first
   record. With the probe deferred, that would refuse every launch. A
   selected launch prints one line naming the provider, model and
   origin and saying nothing has probed it. `--allow-unverified` is not
   introduced. D7 applies again when the probe lands. *Retired
   2026-11-26 by S3:* `cct llm test` writes the records, and the gate
   refuses what FR-12 and D7, as the owner amended them that day,
   refuse; `--allow-unverified` is parsed. The "not probed" line is
   gone: a launch names its target, with the gate's notice when it has
   one.
2. **Resume is not enforced (FR-17 to FR-19, D9).** No stamp exists,
   so the launcher can neither restore a session's target nor refuse a
   different one. `--llm` is accepted with `--continue` and `--resume`;
   the help and the guide say to resume with the target a session was
   started with. The refusals arrive with the stamps. *Retired
   2026-11-25 by S4:* the stamps exist, and FR-17 to FR-19 apply, with
   S4's notes there.
3. **A Claude Code binding to a `managed` provider.** FR-14 gives
   Claude Code one protocol and reserves `managed` for Kiro. This slice
   accepts `harness = "claude-code"` on a managed provider's llm, with
   no endpoint, meaning Claude Code's own login: `ANTHROPIC_MODEL` is
   set, and `ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN` and every
   alias remap are removed, so the session is Anthropic's from a shell
   configured for a gateway. `ANTHROPIC_API_KEY` passes through, as
   FR-2 says of a variable the harness itself requires.
   `small_fast_model` is refused on such a binding.
4. **Alias mapping (FR-20).** FR-20 sets all four alias variables to
   `small_fast_model` when given. That would run every subagent that
   asks for `opus` or `sonnet` on the small model. Implemented: Opus,
   Sonnet and Fable are the main model; Haiku and
   `ANTHROPIC_SMALL_FAST_MODEL` are `small_fast_model`, else the main
   model. The owner's own working configuration maps them this way.
5. **`ANTHROPIC_DEFAULT_FABLE_MODEL` (FR-20).** The installed Claude
   Code (2.1.329) carries this alias variable; FR-20 predates it. It is
   set with the others, or the `Fable` alias would name an Anthropic
   model on a third-party endpoint.
6. **`auth_header = "none"` sets a placeholder (FR-20).** FR-20 sets
   nothing. With no credential variable Claude Code falls back to its
   own login, which FR-2 says must never reach a custom endpoint. The
   adapter sets `ANTHROPIC_AUTH_TOKEN` to the literal `none`, as every
   local-endpoint recipe in this repository already does (`dummy`,
   `ollama`). The capture shows `authorization: Bearer none` arriving.
7. **The clear-list is wider (FR-20, FR-30).** Added, from the names in
   the installed binary: the `CLAUDE_CODE_USE_ANTHROPIC_GOOGLE_CLOUD`
   and `CLAUDE_CODE_USE_MANTLE` switches and the Bedrock-Mantle, AWS
   and Google Cloud base URLs. Added, because each would point a
   session on one model at another's: `CLAUDE_CODE_SUBAGENT_MODEL`, and
   whichever of `CLAUDE_CODE_MAX_OUTPUT_TOKENS`,
   `CLAUDE_CODE_AUTO_COMPACT_WINDOW` and `CLAUDE_CODE_EFFORT_LEVEL` the
   binding does not set. Added by the owner's ruling of 2026-11-20:
   `CLAUDE_CODE_USE_GATEWAY` and `ANTHROPIC_UNIX_SOCKET` on every
   selected launch, and `CLAUDE_CODE_OAUTH_TOKEN` on a launch to an api
   endpoint. The capture shows why: Claude Code sends that login token
   as the bearer to whatever base URL it is given when no other
   credential is set, and a socket variable takes the request away from
   the base URL altogether. On a managed provider the login token
   passes through, like `ANTHROPIC_API_KEY`. Added by a second ruling
   the same day, for an api endpoint only and passed through on a
   managed provider: `CLAUDE_CODE_OAUTH_REFRESH_TOKEN`,
   `CLAUDE_CODE_GATEWAY_TOKEN`, and the file-descriptor forms
   `CLAUDE_CODE_OAUTH_TOKEN_FILE_DESCRIPTOR`,
   `CLAUDE_CODE_API_KEY_FILE_DESCRIPTOR` and
   `CLAUDE_CODE_GATEWAY_TOKEN_FILE_DESCRIPTOR`. The capture shows a key
   and a login token read from a file descriptor reaching a custom base
   URL. Added by a third ruling that day, after #480 merged, again for
   an api endpoint only: `ANTHROPIC_IDENTITY_TOKEN` and
   `ANTHROPIC_IDENTITY_TOKEN_FILE`, the workload-identity token by
   value and by file. The capture shows Claude Code posting it to the
   base URL's `/v1/oauth/token` when a federation rule and an
   organization id are set and no other credential is. Seen in the
   binary and left alone, nothing established or ruled about them:
   `CLAUDE_CODE_WEBSOCKET_AUTH_FILE_DESCRIPTOR` and
   `CCR_AGENT_PROXY_TOKEN_FILE_DESCRIPTOR`, and the AWS and Foundry
   keys, which need a provider switch that is removed.
8. **Two more binding keys (FR-20).** `auto_compact_window` and
   `reasoning_effort`, beside `small_fast_model` and
   `max_output_tokens`. Without them a target cannot reproduce the
   owner's existing per-provider configuration, and the values would
   stay exported in a shell.
9. **Removal by `unset`, not `env -u` (FR-30).** The launcher removes
   and exports in its own process immediately before `exec`. The child
   environment is the same, and the credential is never an argument of
   any process, which `env NAME=value` would make it for an instant.
10. **A settings `env` block is refused (FR-20, B1's question).** The
    capture answers the question FR-20 left open: Claude Code 2.1.329
    applies a `settings.json` `env` block over the environment it is
    started with, for the API client as well as for tools. The adapter
    refuses a launch when the user or project settings name a routing,
    credential, model or quirk variable the plan sets or removes, by
    file and name, never value. By the owner's ruling of 2026-11-20 the
    three tuning variables are said, not refused: a settings file that
    sets `CLAUDE_CODE_MAX_OUTPUT_TOKENS`,
    `CLAUDE_CODE_AUTO_COMPACT_WINDOW` or `CLAUDE_CODE_EFFORT_LEVEL`
    gets a notice that its value is the one the session uses, also when
    the binding sets its own, and the launch goes ahead. Without `jq`
    the check is skipped with a notice.
11. **No ambient #399 notice on a selected launch (B3).** B3 retires
    the notice for an endpoint that declares `rejects-dynamic-tools`.
    It is skipped for every selected launch: it describes the shell's
    own gateway variables, which the plan replaces.
12. **An existing tmux session is refused.** Not in the text: the
    launcher attaches to an existing session for the project. With
    `--llm` it refuses instead, since that session runs whatever it was
    started with.
13. **`--llm` in a headless argument list.** The `-p` path forwards its
    arguments verbatim. `--llm <target>` and `--llm=<target>` are taken
    out wherever they appear, so an argument that is exactly `--llm`
    cannot be passed to `claude` through the launcher.
14. **The typed-command refusal is for control characters (FR-10).**
    FR-10 refuses a project path that `%q` can only render as `$'…'`,
    taking that to mean control characters and newlines. bash 3.2
    writes printable non-ASCII that way too: a path with CJK characters
    even in a UTF-8 locale, any non-ASCII path in a C locale. bash and
    zsh, the shells a pane runs, both read that form. By the owner's
    ruling of 2026-11-20 the launcher refuses a control character (the
    C0 controls, DEL, and the C1 controls in their UTF-8 form) in the
    project path, its own path or a forwarded flag, and types printable
    non-ASCII. A typed command with such a path and flag was read back
    byte for byte by bash and by zsh, in a C and in a UTF-8 locale.

**Evidence.** `specs/llm-catalog/verification/claude-code-capture.md`
(the real binary against local stub endpoints); `tests/test-llm-
catalog.sh` and `tests/test-llm-launch.sh`.

## User Scenarios

1. **Configure once, pick per launch.** A developer adds a provider,
   an endpoint, an LLM and a binding to `~/.cct/
   llms.toml`, names the credential's environment variable, and runs
   `cct llm validate`. Later they start Claude Code on a project with
   `claude-code --llm deepseek-pro .`; the session runs against the
   DeepSeek endpoint with the named model, and the cmux workspace shows
   only `claude-code --llm deepseek-pro`.

2. **Nothing selected, nothing changed.** The same developer runs
   `claude-code .` with no `--llm`. The launcher injects no provider or
   model variable; Claude Code starts exactly as it did before this
   feature, including any gateway the developer configured natively.

3. **Refused before the harness starts.** A target whose endpoint
   speaks only the OpenAI Responses protocol is bound to Claude Code.
   `claude-code --llm responses-qwen .` exits before `claude` is
   executed with: "`responses-qwen@responses-claude` is `unsupported`
   on claude-code: endpoint `spark-responses` speaks openai-responses,
   claude-code speaks anthropic-messages". `cct llm compatibility
   responses-qwen` shows the same table.

4. **Probe before trusting.** `cct llm test deepseek-pro --harness
   claude-code` runs a headless Claude Code session through the
   resolved launch plan on a canary that exercises every capability
   the binding requires. The per-capability results, the effective
   model the harness reported, the rule version and the execution
   digest are recorded; the pair's state becomes `supported`. Removing
   tool-call support at the endpoint makes the `tool_call` check fail
   on the next probe, and the state becomes `incompatible`. A probe
   that times out records an attempt and leaves the earlier conclusive
   result in place.

5. **Resume keeps identity.** A session started with `--llm
   deepseek-pro` is later resumed with `claude-code --resume <id>`. The
   launcher restores the recorded binding, so the gateway variables the
   transcript needs are present again. `claude-code --resume <id> --llm
   spark-qwen` is refused with a recommendation to start or fork a
   session. A bare `claude-code --continue` is native: the launcher
   does not guess which session Claude Code will pick.

6. **Project narrows, never grants.** A repository's
   `.code-copilot-team/config.toml` lists `allowed = ["deepseek-pro"]`
   under `[llm]`. `--llm spark-qwen` in that project is refused; a
   project file carrying `credential_env`, an endpoint or any other
   key under `[llm]` is refused by name, so a cloned repository cannot
   redefine a user's target or introduce a credential.

7. **Explain the launch without secrets.** `cct harness explain
   claude-code --llm deepseek-pro` prints the launch plan: executable
   and arguments, the names of the variables that will be set (never
   their values, only whether each is currently set), the sanitized
   endpoint, the compatibility state with its evidence, both digests,
   and what will be cleaned up afterwards.

8. **Managed harness.** A Kiro user binds `llms.kiro-sonnet`
   (provider `kiro`, a Kiro model id) and runs `kiro-code --llm
   kiro-sonnet .`; the launcher passes `--model` and nothing else. A
   Kiro binding that names an endpoint is `unsupported`, and every
   harness list says so.

9. **Routing references the catalog (G).** A routing profile declares
   `llm = "deepseek-pro"` and `binding = "deepseek-claude"` instead of
   repeating provider, model, protocol, base URL and credential name.
   Interactive, cmux, headless and routed launches of that binding
   resolve the same launch-identity digest and stamp the same provenance.

## Requirements

### Catalog

- **FR-1 File and location.** The catalog is `llms.toml` in the CCT
  home, `${CCT_HOME:-~/.cct}/llms.toml` (D2; *amended 2026-11-14 when
  #411 landed first*: the home helper is #411's resolver,
  `scripts/session_analytics/home.py` / `scripts/lib/cct-home.sh`, and
  `CCT_HOME` is the one override, so no `CCT_LLM_HOME`). The same
  resolver places the compatibility records and the session stamps.
  The file has `schema_version = 1`, `[providers.<id>]`,
  `[endpoints.<id>]`, `[llms.<id>]` and `[bindings.<id>]` tables. Ids
  match `[A-Za-z0-9][A-Za-z0-9_-]*` and are unique within their table.
- **FR-2 Entities.** A provider has `display_name`, `kind`
  (`api` | `managed`), `credential_mode`, `credential_env` (an
  environment-variable name; required when `credential_mode =
  "env"`, refused otherwise), optional `data_policy` (the routing
  vocabulary). An `api` provider's mode is `env` or `none` (`none` is
  an unauthenticated local endpoint); `native` is refused for `api`
  providers, because sending a harness's ambient first-party login to
  a custom endpoint has no defined semantics. A `managed` provider's
  mode is `native` only: the harness authenticates by its own login,
  CCT never names, reads or materializes a credential for it, and a
  variable the harness itself requires (Kiro headless reads
  `KIRO_API_KEY`) passes through the inherited environment untouched
  like any other variable. An endpoint has
  `provider` (an `api` provider), `protocol` (closed: `anthropic-
  messages` | `openai-chat` | `openai-responses`), `base_url` or
  `base_url_env` (exactly one), `auth_header` (`none` | `bearer` |
  `x-api-key`; `none` required when the provider's credential mode is
  `none`, refused with `env`), optional `quirks` (closed list; v1
  defines `rejects-dynamic-tools`, the #399 gateway behaviour). An
  llm has `provider`, `model` (the remote or managed model id),
  optional `context_window`, `reasoning` (boolean) and `input`
  (`text` | `image` list). A binding has `harness` (closed:
  `claude-code` | `codex` | `pi` | `kiro`), `llm`, `endpoint`
  (required for an `api` provider, refused for `managed`) and
  harness-specific optional keys enumerated per adapter (FR-20–23); a
  key another harness owns is refused by name. *S10 note (2026-12-03), on
  the owner's ruling of that day:* routing now consumes a provider's
  `data_policy`, so the catalog accepts it, in routing's vocabulary
  (`approved-cloud` | `local-only`); a routing profile that names one of
  the provider's llms takes it (FR-25's S10 note).
- **FR-3 Grammar.** The file is parsed by the same constrained-TOML
  grammar the routing registry accepts (comments, one root key, table
  headers, bare keys, basic strings, integers, booleans, single-line
  string arrays); anything else is rejected by name, never
  approximated. The grammar is shared with `routing-config.sh` by
  extracting its line lexer into `scripts/lib/cct-toml.sh` (D4); the
  routing suite's 365 assertions pin the extraction.
- **FR-4 Credentials are references.** No catalog field may hold a
  credential value; the secret-shape scan from the routing library
  runs over every value. Read-only commands may report whether a
  named variable is set. Only the child-side resolver (FR-10) reads
  its value, immediately before `exec`, and only into the child's
  environment. No CCT code path prints, logs, stamps or passes a
  credential value as an argument. Secure-store references are
  deferred (Constraints) and recorded as a narrowing.
- **FR-5 Validation.** `cct llm validate` reports every grammar and
  semantic violation by line and name: dangling references, duplicate
  bindings for one `(harness, llm, endpoint)`, protocol not in the
  closed set, credential mode and auth header disagreeing, `base_url`
  with userinfo, query or fragment, managed provider with an endpoint,
  endpoint on a managed provider, and binding keys owned by another
  harness. Exit 0 valid, 1 violations, 2 unreadable. The resolved
  value of `base_url_env` is checked by the same URL rule (absolute
  http(s), no userinfo, query or fragment) every time it is read:
  read-only commands report the binding `unavailable` with the
  reason, and the exec step refuses before any harness starts.

### Read-only CLI

- **FR-6 Commands.** `cct llm list`, `cct llm show <id>`, `cct llm
  validate`, `cct llm compatibility [<target>] [--harness <h>]`,
  `cct llm test <target> --harness <h>`, `cct llm sessions
  [--harness <h>] [--project <p>]` and `cct harness explain <h>
  --llm <target>` are dispatched by `scripts/cct` to
  `scripts/llm-cli.sh`. Every command has `--json`; the JSON is what
  Studio consumes. `test` is the controlled probe path (FR-15), the
  only command that starts a harness. `sessions` lists stamps and
  promotes `attempted` stamps to `established` by reading the
  harness's own session record for the generated id (Claude Code's
  transcript under `~/.claude/projects/`, Pi's session file; Codex
  and Kiro per capture), read-only on harness files, never reading a
  credential or a transcript body beyond the session's model field;
  its JSON lists each stamp with status, identity and the evidence
  that promoted it. `start` and `exec` are defined in A so adapters
  share them (D15): **start** chooses the session vehicle
  (multiplexer or direct), validates the target statically, and types
  or runs the id-only command; **exec** is the child-side step that
  resolves the plan, applies the compatibility gate, writes the stamp,
  materializes credentials and execs the harness. `start` never
  reads a credential value; `exec` never touches a multiplexer.
  *S9 note (2026-12-03), on the owner's rulings of that day
  (`origin/2026-12-03-s9-rulings.md`):* `cct harness start <harness>`
  runs the harness's installed launcher, which chooses the vehicle and
  validates the target before any harness runs: claude-code's opens a cmux
  or tmux pane, and codex-code, pi-code and kiro-code run in the current
  terminal. `cct harness exec <harness>` runs the same launcher and never
  a multiplexer: claude-code is given `--shell direct`, a new launcher
  option that runs claude in the current shell (ruling 1), except on a
  headless `-p` run, which opens no pane. The launchers are each already
  the child-side step, so neither command reads the catalog itself.
  `cct llm edit` joins the commands: without an edit it lists the fields
  FR-26 lets Studio change, their values and the catalog's sha256; with
  edits it changes them in place (FR-26's S9 note).
- **FR-7 Redaction.** Every output path (text, JSON, stamps, records,
  journal lines, error messages) passes through one redaction
  function that prints credential variable names only and renders an
  endpoint as its `origin` alone, exactly the `rt_sanitize_origin`
  grammar (`scheme://host[:port]`, http(s) only, host lower-cased,
  userinfo, path, query and fragment dropped) that
  `routing-result.sh`'s `RR_ORIGIN_RE` validates and must keep
  validating. Nothing durable or human-readable carries the path or a
  hash of it: the supervisor drops the path so "a base URL carrying a
  token or a tenant path can never become durable evidence", and an
  unsalted hash of a guessable segment could be recovered by trying
  candidates. Two endpoints behind one origin are told apart by the
  opaque launch-identity digest (FR-9), which binds the full resolved
  URL without exposing it. Tests plant a path token and assert its
  absence from every stamp, record, log and command. The sanitizer
  moves to `scripts/lib/cct-endpoint.sh`
  with its own tests; the supervisor sources it, `origin` output is
  byte-identical for its existing callers, and the "single-sourced in
  cooldown-supervisor.sh" comments in `routing-result.sh` and
  `tests/test-routing-config.sh` are updated to the new location. The benchmark evidence code's `_endpoint_
  identity` (origin, readable path and full-URL hash) is a third
  convention and is recorded as follow-up, not changed here. The
  function also scrubs any wired secret value from captured child
  output before it is persisted.
- **FR-8 Resolution rule for `--llm <target>`.** A target is `<llm>`
  or `<llm>@<binding>`. `<llm>` resolves to the one explicit binding
  for `(harness, llm)`; several explicit bindings require the
  `@<binding>` form; none refuses with the remedy "add a binding".
  No binding is ever inferred (D5), so every probe record and stamp
  has a stable binding key.

### Resolution and launch plan

- **FR-9 LaunchPlan.** A resolver turns `(harness, target, project,
  resume-intent)` into a plan with: `executable`, `argv`, `env_set`
  (names and values, values present only in the child-side process),
  `env_names` (the redacted view with set/unset per name), `env_clear`
  (the variables FR-30 removes, by name), `overlay`
  (files written for the harness, each with an owner and a lifetime:
  `none`, `launch`, `session`), `identity` (harness, harness version,
  llm id, binding id, provider, endpoint sanitized, protocol,
  requested model), `compatibility` (state, evidence, rule version)
  and three digests, each sha256 over a canonical JSON tuple:
  `catalog_digest` (provenance: the declared provider, endpoint, llm
  and binding tables, environment-independent, the
  `rc_profile_tuple` construction); `launch_identity_digest` (what
  the launch executes as: the resolved endpoint value including its
  path, protocol, auth header, credential variable name and mode,
  remote model, quirks and every launch-affecting adapter option, the
  `rc_identity_digest` construction, never stored in clear); an
  `options_digest` over the tuning keys that do not change the target
  (`small_fast_model`, `max_output_tokens`, `reasoning_effort`,
  `thinking`; *amended 2026-11-23, S1, plan amendment 2:* and
  `auto_compact_window`, a Claude Code binding key since the
  launch-first slice's departure 8); and `evidence_digest` (launch identity plus options,
  harness version and rule version, the key for probe validity).
  Quirks stay in launch identity because they change the request
  shape. Resume enforcement compares launch identity only, so a
  harness upgrade, a display-name edit or a changed output limit never
  refuses a resume; an options change is reported. No digest ever reads or
  includes a credential value, exactly as the routing digest never
  reads `credential_env`. Hashing the resolved endpoint reads
  `base_url_env`'s value, which is not a credential, so read-only
  commands may compute all three digests; only the exec step reads
  `credential_env`'s value.
- **FR-10 Child-side resolution.** The command placed in cmux, tmux,
  shell history or a log carries only stable ids (the launcher name,
  `--llm <target>`, the project path, resume flags). The process that
  execs the harness runs the resolver, reads `credential_env`'s
  value, and execs the harness with the child environment; the outer
  launcher never has the value. For Claude Code this is the existing
  launcher running inside the multiplexer pane it created. Ids are
  constrained; the project path is not. A typed command is built with
  the launcher's existing `printf %q` primitive for every element and
  targets bash and zsh, the shells the multiplexer panes run; a
  project path that `%q` can only render as `$'…'` (control
  characters, newlines) is refused before anything is typed, since
  `sh` and fish would not parse it. Direct execution passes argv
  arrays, never a joined string. Tests use paths with spaces, quotes,
  `$( )` and `;` and prove that no second command runs and the
  harness receives the path intact, and a newline path is refused.
- **FR-11 Native behaviour preserved.** Without `--llm` (and without
  a stamp restored by exact resume under FR-18) the launcher sets no
  provider, model, protocol or compatibility variable and passes no
  model or provider flag; the only gateway-related behaviour that
  remains is the #399 notice, which prints and changes nothing. A
  mutation test removes the guard and expects the suite to fail.
- **FR-12 Refusal before launch.** A session launch whose
  compatibility state is `unsupported`, `incompatible`, `unavailable`
  or `unverified` is refused with exit 3, the state, the reason and a
  remedy, before the harness executable runs. `--allow-unverified`
  launches an `unverified` plan with a notice; it never records
  `supported`, the stamp records that the gate was bypassed, and it
  never bypasses a launch-identity mismatch (FR-19) (D7). The
  controlled probe path `cct llm test` is exempt from the
  `unverified` and `incompatible` refusals and bound by FR-15.
  *Amended 2026-11-26, S3, open decision 1, by the owner
  (`origin/2026-11-26-s3-rulings.md`):* a plan that is `supported` on
  a record measured on an older harness version (FR-13) launches with a
  notice naming both versions and the `cct llm test` command that tests
  the target again. Every other refusal stands.

### Compatibility

- **FR-13 States.** Closed set, computed per binding. `supported`:
  the latest conclusive probe record passed every capability the
  binding requires and matches the current evidence digest.
  `unsupported`: the rule table says the harness cannot speak
  the binding's protocol or honour a declared quirk, or a managed
  harness was bound to an endpoint. `unverified`: statically
  supported, no conclusive record for the current evidence digest
  (a changed endpoint, option, harness version or rule version all
  degrade here). `unavailable`: the credential variable is unset or
  empty under `env` mode, the base URL variable is unset or its value
  fails the URL rule, the harness executable is missing, or its
  version is below the adapter's minimum. `incompatible`: the
  conclusive record for the current evidence digest failed with
  behavioral evidence (a
  rejected request shape, a required capability that ran and did not
  do what was asked). An authentication failure is `unavailable`
  evidence, and a transport failure, timeout, crash or unparseable
  output is `unverifiable`; neither ever produces `incompatible` and
  neither overwrites a conclusive record. *Amended 2026-11-26, S3,
  open decision 1, by the owner (`origin/2026-11-26-s3-rulings.md`):*
  `supported` also covers a newer harness. The latest conclusive record
  whose evidence matches the current evidence in everything but the
  harness version passed, and the installed harness is newer than the
  version that record was measured on. The state then names that
  version, and FR-12 launches it with a notice. A changed endpoint,
  option or rule version, a latest conclusive record that failed, and
  a harness older than the record's still give `unverified`.
- **FR-14 Rule table.** The static rules are data with a
  `rule_version`: per harness the protocols it speaks (`claude-code`:
  anthropic-messages; `codex`: openai-responses, and openai-chat only
  once the Codex adapter's capture proves the installed CLI accepts
  it; `pi`: openai-chat, openai-responses, anthropic-messages;
  `kiro`: managed only), the quirks it can honour, and the
  capabilities each harness requires of a binding. *Amended
  2026-11-23, S2, plan amendment 3:* the table also states whether a
  harness may be bound to a `managed` provider with no endpoint;
  `claude-code` may, meaning Claude Code's own login (the launch-first
  slice's departure 3). The table is `shared/llm/compat-rules.json`;
  its Codex and Pi rows carry S0's captures. A declared quirk
  is configuration, never evidence. Changing the table changes
  `rule_version`, which degrades `supported` to `unverified`. *S6 note
  (2026-11-30), on the owner's ruling of that day
  (`origin/2026-11-30-s6-rulings.md`):* from S6's capture, the `codex`
  row requires neither `model_identity` nor `limit_controls`: Codex shows
  neither the model the endpoint reports nor an output cap
  (`verification/codex-capture.md`, sections 4 and 12), so both read
  `not_applicable` for Codex. The table is version 3, and a target tested
  under version 2 reads `unverified` until tested again. *S7 note
  (2026-12-01), on the owner's ruling of that day
  (`origin/2026-12-01-s7-rulings.md`):* from S7's capture, the `pi` row
  does not require `model_identity`: Pi records only the model it was set
  to, never the one the endpoint reports, so it reads `not_applicable` for
  Pi; `limit_controls` stays, since a registered model's `maxTokens` reaches
  the request (`verification/pi-capture.md`, section 10). The table is
  version 4. *S8 note (2026-12-02), on the owner's ruling of that day
  (`origin/2026-12-02-s8-rulings.md`):* from S8's capture, the `kiro` row
  requires neither `model_identity` nor `streaming`: headless Kiro prints
  only its final reply and records only the model it was set to
  (`verification/kiro-capture.md`, sections 2 and 3), so both read
  `not_applicable` for Kiro. The table is version 5.
- **FR-15 Behavioral probe.** `cct llm test <target> --harness <h>`
  is the controlled probe path: it may execute a target that is
  statically supported and available even while its state is
  `unverified` or `incompatible`, and it refuses `unsupported` and
  `unavailable` targets with the same reasons a launch would. The
  transition `unverified` → `supported` through one `test` run is
  pinned by a regression test. Every probe runs under a watchdog:
  `CCT_LLM_PROBE_TIMEOUT_SEC` (default 120) ends the harness with
  `TERM`, then `KILL` after ten seconds, on its own process group so
  no child survives; expiry is classified `unverifiable`, never
  `incompatible`; the bounded runner is the routing probe's. The
  probe runs the harness headless through the resolved plan on a
  canary and records a per-capability matrix, each `pass | fail | unverifiable |
  not_applicable`: `auth`, `model_identity` (the effective model the
  harness's machine-readable output reports, compared with the
  requested one; `unverifiable` when the harness reports none),
  `streaming`, `system_prompt`, `tool_call` (one tool invocation),
  `tool_result` (the tool's result read back and used), `output_
  parsing` (the harness's result parsed cleanly), `clean_exit`,
  `reasoning_control` (when the llm declares `reasoning`),
  `image_input` (when the llm declares `image`), `limit_controls`
  (declared context and output limits honoured where the harness
  exposes them). The required set per harness comes from the rule
  table; a `not_applicable` check never blocks. The canary primitives
  (prompt, nonce, marker file, classification, secret scrub) are
  shared with `routing-probe.sh`; routing's accounting, caps and
  state transitions are not reused (D6). A test seam
  (`CCT_LLM_PROBE_CMD`) replaces the harness with a mock that receives
  the same environment and argv. **Negative controls:** a stub
  gateway (`tests/fixtures/llm-stub-gateway.py`, a local HTTP server
  speaking the three protocols) with switches that drop tool calls,
  ignore tool results, disable streaming, report a different model
  id, ignore the system prompt, reject the request shape, reject
  authentication, exceed declared limits and time out; every
  capability check has a test showing it fails under its switch and
  yields the state FR-13 assigns. In CI the stub gateway runs behind
  the mock harness; the owner-run capture of each API-harness adapter
  slice (Claude Code, Codex, Pi) runs it behind the real harness and
  quotes the matrix. **Managed-harness evidence contract** (Kiro): no
  endpoint can be injected, so the stub gateway does not apply and no
  endpoint-injection negative control is claimed; the matrix covers
  only what headless output exposes (`model_identity`, `streaming`,
  `tool_call`, `tool_result`, `output_parsing`, `clean_exit`), marks
  the rest `not_applicable`, and its negative controls are an unknown
  model id (behavioral `fail`) and a missing `KIRO_API_KEY`
  (`unavailable`). **Ambient-credential control:** every probe and
  launch test plants a sentinel credential and a sentinel provider
  switch in the ambient environment and asserts that the stub gateway
  and the stub harness never receive them (FR-30). Probe temporary
  directories are removed on exit and on signal. *S3 notes
  (2026-11-26), for Claude Code (`scripts/lib/llm-probe.sh`), from runs
  of the real `claude` 2.1.332 behind the stub gateway:*
  - *The canary.* `claude -p --output-format stream-json --verbose
    --include-partial-messages --no-session-persistence`, with
    `--append-system-prompt` giving a token, in a private directory. The
    canary's one command is a script there, `sh canary.sh`, which writes
    the marker file and prints a nonce from a file only the tool can
    read; the one reply line holds the canary's marker, the system
    prompt's token and what the command printed. `--allowedTools` allows
    that command alone (`Bash(sh canary.sh)`), and no permission mode
    accepts edits: the endpoint is the model, and a command of its own in
    the same tool call is refused, the whole call with it, which the
    real binary does whether the extra command acts inside the directory
    or outside it (#547's review). The user's own permission rules still
    apply, as in a launch, and one that allows all of Bash let that
    command run; so both runs also get a `PreToolUse` hook through
    `--settings`, which Claude Code runs before every tool call whatever
    those rules allow, and which lets only the canary's command through.
    It held against `allow: ["Bash"]`, `defaultMode: bypassPermissions`
    and an approving user hook. `disableAllHooks` in the user's settings
    file, and `CLAUDE_CODE_SIMPLE` or `CLAUDE_CODE_SAFE_MODE` in its env
    block or the environment, turn it off, and `cct llm test` then
    refuses before anything runs, naming the cause; `--without-guard`
    runs it unguarded, with a warning (the owner's ruling of 2026-11-27).
    Managed settings are not read. The hook is an
    inline command, since one that cannot run lets the call through. Every built-in tool is still offered, so the request
    is a launch's: the owner chose that over `--tools Bash` on 2026-11-27
    (`origin/2026-11-26-s3-rulings.md`). A settings
    file's `env` block that sets a variable the plan controls refuses the
    test as it refuses a launch, since the run would measure another
    endpoint, credential or model; a tuning key is said. When the llm declares image input, a second run puts a
    32x32 red image in the prompt (`--input-format stream-json`) and
    asks its colour. Claude Code sends adaptive thinking itself, so
    `reasoning_control` is read from that run's thinking blocks, and
    `limit_controls` from each response's streamed `message_delta`,
    against the binding's `max_output_tokens`. `model_identity` compares
    with the model as Claude Code sends it: without a context suffix
    such as `[1m]`, which it strips. A reported name whose parts (split
    at anything not a letter or digit) hold the requested name's parts,
    whole and in order, or the other way round (an alias Claude Code
    resolved, a dated id), passes, and the attempt keeps the reported
    names as `reported_models`; a later test that reports others passes
    too, and its detail says the alias moved. The owner ruled so on
    2026-11-27, after `cct llm test opus` came back `unverifiable` on
    Claude Code's own login (`origin/2026-11-26-s3-rulings.md`); #555's
    review asked for whole parts, so that `octopus-7` or `o` for `opus`
    fails, and an empty name is `unverifiable`. `cct llm list`, `cct llm
    show` and `cct harness explain` give the tested state a launch gets:
    in their text, and in their JSON as `launch_state` and
    `launch_reason`, beside the static `state` (`compatibility` in
    explain's).
  - *The verdict.* A refused credential, which Claude Code reports in
    its `api_retry` records, is an attempt of its own, `unavailable`,
    unless the endpoint had asked for a command beyond the canary's;
    the probe sets `CLAUDE_CODE_MAX_RETRIES=1`, so that it is reported
    at once rather than after minutes of retries. Both runs pass
    `--max-turns 4` (the canary needs two): an endpoint that keeps asking
    for tools stops there, with a result of subtype `error_max_turns`,
    after a few requests rather than at the bound. That stop decides
    nothing by itself; but Claude Code ends the run as it reports any
    error, its output whole, unlike the watchdog or a crash, so a
    required capability that already failed in that output, a tool call
    beyond the canary's among them, still fails the run (#557's review).
    The image run's stop is read as the first run's is.
    Claude Code 2.1.332 takes the option without listing it in `--help`;
    one that refuses it, failing before it writes a record with an error
    that names it, in whatever words, is run again without it, and `cct llm
    test` says so; its `--json` and the attempt give `turn_limit`, `4`,
    or `null` for a run without it. A run that fails before it writes a
    record, given the option, says so in its detail. `tests/test-llm-cli.sh` fails when
    the S4 capture's option list (section 12) loses it (the owner's
    ruling on #556, 2026-11-28). A 400 or 422 is a
    rejected request shape only when its message says so (an unsupported
    parameter, field, header or tool; a validation error): then
    `output_parsing` fails and the outcome is a behavioral `fail`. An
    exhausted balance or an unknown model is a 400 too, and decides
    nothing. Any tool call the endpoint asks for other than the canary's
    command, in either run, fails `tool_call`, refused or not, and the
    detail says whether Claude Code refused it or ran it, where its
    output shows which. A run through `CCT_LLM_PROBE_CMD` is said, and recorded as
    `unverifiable`: the seam never decides the gate. A run the watchdog ends, and a crash
    (an exit other than 0 or 1, or 1 with no error result), fail `clean_exit`
    and are `unverifiable`, as are any other error and an unparseable
    result; a capability such a run shows failing is `unverifiable` too,
    whatever was printed before. One thing still decides such a run: a
    tool call beyond the canary's, in a whole record, which a cut-off
    cannot make up, fails `tool_call` and the run, and outranks a
    refused credential, which then decides nothing either (#557's
    verification, 2026-11-29, and the review of 052c0f3). A required
    capability that could not be checked is
    `unverifiable`. The record's excerpt has the credential,
    the endpoint's path, the probe directory and the home directory
    taken out.
  - *The switches.* drop tool calls (`tool_call`), ignore tool results
    (`tool_result`), disable streaming (`streaming`; Claude Code then
    retries without it, with no streamed events), another model id
    (`model_identity`), ignore the system prompt (`system_prompt`),
    reject the request shape (`output_parsing`), reject authentication
    (`auth`), exceed declared limits (`limit_controls`), time out
    (`clean_exit`), and, for the two conditional capabilities, drop the
    thinking (`reasoning_control`) and ignore images (`image_input`).
    More answer in ways that decide nothing: a 500; a 404 naming the
    request path, which shows the path kept out of the record; a 400 for
    an unknown model, and one for an exhausted balance. Two report a
    dated model id that contains the requested name, the second a later
    one, as when an alias moves: both pass. One appends a command of its own
    to the canary's tool call, which must not run; another asks for one in
    a call beside the canary's (#549); and another asks for one in the
    image run. The capture runs them again under a user rule
    that allows all of Bash, which the hook blocks, and the first with
    hooks turned off as well, when the command runs and the test still
    fails. The mock harness runs `--settings` hooks, and reads the user's
    allow rules and what turns hooks off, as the real binary was seen to.
    For a Claude model name, Claude Code puts a system-role token budget
    after each tool result; the stub reads a tool result past it, and
    the mock sends it, as the real binary was seen to (#556). One more
    switch never answers, asking for the tool after every result, and
    the turn limit ends it; another does so in the image run alone. Three
    more never answer a request that carries a tool result, or answer it
    with a 500 or a 401: with the command of its own, the run still fails. The
    mock harness can crash after its answer, print output that does not
    parse, and ignore `TERM`, so that the watchdog's `KILL` ends it.
  - *Departures.* The stub gateway speaks Anthropic Messages only: Claude
    Code speaks only that, and the OpenAI protocols come with S6 and S7,
    which can test them. The watchdog's `KILL` follows `TERM` by ten
    seconds through an argument the shared runner gained; routing keeps
    its two.
  *S8 note (2026-12-02), on the owner's rulings of that day:* Kiro's
  matrix also reads `model_identity` and `streaming` `not_applicable`
  (FR-14's S8 note), so a Kiro test covers `tool_call`, `tool_result`,
  `output_parsing` and `clean_exit`. A logged-in `kiro-cli` needs no
  `KIRO_API_KEY` (`verification/kiro-capture.md`, section 0), so the
  `unavailable` control is a failing `kiro-cli whoami` with no
  `KIRO_API_KEY` set, decided before any prompt is sent. The guard is a
  preToolUse hook in a temporary local agent, `.kiro/agents/cct-probe.json`
  in the probe's directory, run with `--agent cct-probe`: the capture shows
  such a hook letting one shell command through and blocking the others
  with exit 2 (section 5). As Codex's, it counts the calls and stops Kiro
  past four. The probe names `--agent-engine v2`, the engine Kiro runs
  headless by default (section 0) and the one the guard was captured on,
  so a later default of v3, whose hooks no capture has seen, cannot turn
  the guard's refusals into a verdict. Each test sends real prompts to Kiro's service under the
  user's login, and says so; the real `kiro-cli` through `cct llm test` is
  `verification/kiro-probe-capture.md`. *S8 review notes (2026-12-05), on
  the owner's rulings of that day
  (`origin/2026-12-05-s8-review-rulings.md`):* the guard's hook and its
  count take the shell tool as `execute_bash` and as `shell`, the two names
  the agent trusts. Kiro prints `[tool] Running: <command>` for each command
  it runs and nothing of the kind for a call a hook blocks
  (`kiro-capture.md`, section 5), so a test in which it ran more commands
  than the guard let through decides nothing, before any failure; an
  `agentSpawn` hook, which would have marked the guard's loading, does not
  run headless (`verification/kiro-review-capture.md`, section 2). After
  its run the test deletes the session Kiro saved for its scratch directory
  with `chat --delete-session` (section 3): the one `chat --list-sessions`
  lists for that directory whose own file names it, never a cloud session,
  which Kiro lists from any directory; one it cannot delete is named.
- **FR-16 Probe records.** Records live under the user home
  (FR-1) at `llm-compat/<harness>/<llm>@<binding>.json` with two
  parts: `latest_attempt` (every run: timestamp, outcome, matrix,
  evidence digest, rule version, harness version, redacted evidence)
  and `latest_conclusive` (updated only by a `pass` or behavioral
  `fail`). `cct llm compatibility` is computed from the catalog, the
  rule table, the environment and these records; it never performs
  network I/O.

### Session and resume

- **FR-17 Stamp on exec.** The exec step writes, before the harness
  runs, `llm-sessions/<harness>/<session-key>.json` with `status =
  "attempted"`, harness and version, llm id, binding id, provider,
  requested model, protocol, sanitized origin, the three digests,
  compatibility state and rule version, whether the gate was
  bypassed, project path, timestamp. Never a credential value
  or variable value. The session key is the harness's session id,
  generated by the launcher and passed where the harness accepts one
  (`--session-id` for Claude Code and Pi; Codex and Kiro per their
  adapter captures) (D9). The stamp is promoted to `established`,
  and enriched with the effective model, only from the harness's own
  session evidence (its transcript or session record for that id),
  observed at a later resume or by `cct llm sessions`; a stamp never
  implies that a session or model was established. *S4 note
  (2026-11-25):* for Claude Code the stamp is
  `llm-sessions/claude-code/<session-id>.json` under the user home,
  written through `cct-statefile.sh`; it also lists the names the
  launch clears (FR-30, `env_clear`), and its gate reads `none yet`
  until S3 builds D7's gate. Its compatibility state is computed at
  launch, so a rule table or compatibility record that cannot be read
  refuses the launch, naming it (FR-29). The session evidence is Claude Code's
  transcript, `~/.claude/projects/<project path, every other character
  a dash>/<id>.jsonl` (`verification/claude-code-session-capture.md`,
  section 9), or, where Claude Code shortened a long path, the file of
  that id under `~/.claude/projects/`. The model of its last reply is
  the effective model. Not a reply of the session: an API error Claude
  Code records as its own assistant entry (model `<synthetic>`), and in
  a fork the source's history copied into its transcript (each entry
  marked `forkedFrom`). *Note on the owner's second review of #539
  (2026-11-25):* a launch computes the stamp once, in the process that
  runs claude, whose environment is the session's. That is the launcher
  itself, or the pane it opens, which need not share the launcher's
  environment: the pane resolves, applies the resume rules and stamps in
  its own, so that a launch identity read elsewhere is never trusted
  (FR-19). The digests are computed once per process
  (`lr_digests_once`), and the compatibility state without resolving the
  target again. The session id goes right after `claude`, ahead of the
  forwarded flags, so that none of them can take it as its value. A
  resume opened in a new pane thus checks its launch identity twice: in
  the launcher, which can refuse before the pane opens, and in the pane.
  The owner ruled on 2026-11-26 to keep both checks
  (`origin/2026-11-25-s4-rulings.md`). *S3 note (2026-11-26):* the
  stamp's gate holds the state the launcher's gate admitted, `supported`,
  or `unverified` under `--allow-unverified`, which `bypassed` records;
  a resume's refresh writes the gate of that launch. The gate runs where
  the launch-identity check runs, so both processes compute the state.
  *S6 note (2026-11-30), on the owner's ruling of that day
  (`origin/2026-11-30-s6-rulings.md`):* Codex names a session itself and
  no option names it (`verification/codex-capture.md`, section 6), so a
  launch writes its stamp under a launch id of its own,
  `llm-sessions/codex/launch-<launch id>.json` with `session_id` null,
  before Codex runs. At the next resume or `cct llm sessions --harness
  codex` it is matched to Codex's session file,
  `$CODEX_HOME/sessions/YYYY/MM/DD/rollout-<time>-<id>.jsonl`, whose first
  record names the id, the provider, the working directory (the physical
  path) and the start time, in UTC (section 9). *S6 note (2026-12-03), on
  the owner's ruling of that day (`origin/2026-12-03-s6-recheck-rulings.md`):*
  a launch that starts a session names its provider
  `cct-<binding>-<launch id>`, which its stamp records (`codex_provider`)
  and Codex writes in the session file, for `exec` and the TUI
  (`verification/codex-provider-id-capture.md`). Its candidates are its
  project's sessions recorded under that id, whenever they started: an
  interactive session's file is written at its first message, so a
  session's start time cannot tell two idle launches apart (the review of
  `62a29c4`). A launch stamped before has no `codex_provider` and its
  sessions record `cct-<binding>`: its candidates are those of its project
  that started from its stamp's second up to the next stamp's of the same
  binding and project, which is that next launch's (Nosherwan's re-check of
  #560: Codex starts a headless session in the second its launch is
  stamped, so a window ending on that second too gave launches in sequence
  two candidates each). Such a launch claims one only when that session is
  its one candidate and it is that session's one claimant, so two launches
  never claim one session, and an ambiguous match claims nothing and is
  listed as such; a claimed stamp is re-keyed `<session id>.json`. *S6
  note (2026-12-04), on the owner's rulings of that day (the same record):*
  every session recorded under a launch's own provider id is that launch's,
  a second conversation inside one interactive session included: each one
  gets the launch's stamp, its fork link read from the session's own record
  (`forked_from_id`); a fork's file names the fork launch's provider id,
  not its source's (`verification/codex-provider-id-capture.md`). An
  interactive launch's stamp stays, listing what it claimed
  (`claimed_sessions`), and is not listed as unmatched; an `exec` launch,
  which runs one session, is settled at its claim (`codex_launch`). The session
  evidence is that file: a reply (an assistant message) promotes the stamp,
  and the effective model is the model of the turn that gave the last
  reply, as Codex records it, since it never records the model the endpoint
  reports. *Note on #560's review (2026-12-01):* a fork's file opens with
  its source's history, copied with the source's turn ids
  (`verification/codex-capture.md`, section 17), so a reply in a turn whose
  id the source's file holds is not the fork's and does not promote its
  stamp; with the source's file gone, nothing does. A match reads the day
  folders of each unmatched launch's window, a day wider on each side, and
  only each file's first record, so a launch that never found its session
  costs its own window, never every folder since; an `exec --ephemeral`
  launch saves no session and gets no stamp. *Note (2026-12-20), #565:* a
  launch's stamp records the process it runs in (`codex_process`): the id,
  which stays Codex's since `codex-code` execs it, the host with its process
  namespace, and `CODEX_HOME`. Only that process names the launch's provider id, so a
  launch whose process is proven to have ended before the session files are
  read, and which the match finds nothing new for, is settled
  (`settled_at`): its folders are not read again, and it stays listed, as
  ended, when it started no session. Proof is one `ps` answer that shows the
  asking shell and either not the process, or one that started over a minute
  after the stamp (a reused id), on the same host and `CODEX_HOME`, and a
  complete scan of the session folders: one that cannot be read leaves the
  launch open. A fresh home with no `sessions` folder yet is an empty scan.
  Anything less leaves the launch open.
  *S7 note (2026-12-01):* Pi creates a session with the id
  `--session-id <id>` names (`verification/pi-capture.md`, sections 3 and
  12), so a Pi launch is stamped under the id it chooses, as Claude Code's
  is (D9), and the id goes ahead of the user's arguments. A fork is
  `--fork <id> --session-id <new>`, stamped under the new id. The session
  evidence is Pi's session file, `<agent dir>/sessions/--<cwd>--/<time>_<id>.jsonl`,
  or under `PI_CODING_AGENT_SESSION_DIR`: an assistant message that ended
  as a reply (`stop`, `toolUse` or `length`) promotes the stamp, and the
  effective model is the model Pi records for it, the one it was set to.
  A fork's file holds its source's entries first, copied with their ids
  and times (section 12), so, as for Codex, an entry whose id the source's
  file holds is not the fork's and its reply does not promote the stamp.
  `--no-session` saves nothing, so it has no stamp.
  *S8 note (2026-12-02), on the owner's ruling of that day:* Kiro chooses
  a session's id and no option sets it (`verification/kiro-capture.md`,
  section 2), so, as for Codex, a launch is stamped under a launch id and
  matched later to Kiro's session file, `~/.kiro/sessions/cli/<id>.json`,
  by directory, start time (`created_at`, UTC) and the model of its first
  turn, one to one. The session evidence is its `<id>.jsonl` holding an
  `AssistantMessage`, and the effective model is the one Kiro records for
  the last turn, the one it was set to (section 3). That is Kiro's v2
  engine, which runs headless sessions. Its v3 engine, kiro-cli 3.8's
  default for an interactive one, keeps a session as `sess_<uuid>` under
  `~/.kiro/sessions/<workspace hash>/`: `session.json` names the workspace
  (`workspacePaths`), the start time (`createdAt`, UTC) and the model the
  session is set to now (`modelId`), with no model per turn, and a reply is
  a `messages.jsonl` record whose `payload.type` is `assistant`
  (`verification/kiro-v3-capture.md`). Such a session is matched on that
  model, so one whose model was changed inside Kiro before it was matched
  stays unmatched. *S8 review note (2026-12-05):* the session files read
  for a match are those last written since the day before the oldest
  unmatched launch stamp, as Codex's day folders bound its; a stamp whose
  time cannot be read leaves every file to read.
- **FR-18 Resume rules.** New session, no `--llm`: native. New
  session with `--llm`: bind and stamp. Resume by exact id, no
  `--llm`: restore the stamped binding when a stamp exists, else
  native. Resume by exact id with the same target: allowed, stamp
  refreshed. Resume by exact id with a different target: refused with
  exit 3 and the advice to start or fork a session. Bare `--continue`
  or an interactive `--resume` picker without `--llm`: native, with a
  one-line notice that identity enforcement needs an exact id. Bare
  `--continue` or the picker **with** `--llm`: refused with exit 3,
  because CCT cannot know which session the harness will pick, so the
  explicit choice would either be ignored or switch the model
  mid-session; the remedy names `--resume <id> --llm <target>` or a
  new session. Identity-safe continuation is not claimed until the
  launcher can establish the exact session the harness will choose.
  *S4 notes (2026-11-25), on the owner's rulings of that date
  (`origin/2026-11-25-s4-rulings.md`), whose choices the owner accepted
  the same day:* an exact id is a UUID, after `--resume` or attached
  (`-r<id>`); `--resume` with a session's name or a search term is the
  picker, and arguments after `--` are text. The arguments are read as
  Claude Code's option parser reads them, with the options of 2.1.332
  that take a value (`verification/claude-code-session-capture.md`,
  section 12). An option that requires a value takes the next argument
  whatever it is, so `--append-system-prompt --resume <id>` starts a new
  session (section 14). A single-dash cluster is read letter by letter,
  and a letter that takes a value takes the rest of the cluster or the
  next argument: `-cd` is `-c -d`, so its `c` is `--continue`; `-pr
  <id>` is `-p -r <id>`, a resume of that id (section 13); `-rc` is a
  resume by the name `c`. The flags are
  read in Claude Code's own order (2.1.332): `--continue` wins over
  `--resume`; `--teleport` and `--from-pr` resume a session Claude Code
  finds for itself and are refused with `--llm` like the picker. A
  stamped session named by id beside any of them is refused, with
  `--llm` or without, before anything runs or its stamp is refreshed:
  Claude Code would resume another session, on this one's target. A resume by exact id with
  `--llm` and no stamp is refused: the target the session was started
  with is unknown, and the refusal names the ways out, a resume without
  `--llm` or `--fork-session`. A fork (`--resume <id> --fork-session`)
  is a new session: with `--llm` any target, stamped under its own id
  with the id it came from; without, native. *S4 departure from this text, accepted by the owner
  2026-11-25:* the native notice prints only where stamps exist, so a
  launcher that never used `--llm` stays as it was (FR-11, FR-27).
  *Note on the owner's second review of #539 (2026-11-25):* `/resume`
  inside a session can open a stamped session on the current
  session's target. The launcher runs only at launch and cannot check
  it, so the guide says to resume a stamped session from the shell.
  *S6 note (2026-11-30):* for Codex an exact id is a UUID after `resume`,
  `exec resume` or `fork`; `--last` (after which Codex reads a word as the
  prompt), no id (the picker) and a session's name are what Claude Code's
  `--continue` and picker are, refused with `--llm` and run with the
  notice without it, and `fork <id>` is the fork. The arguments are read
  with codex-cli 0.147.0's options that take a value
  (`verification/codex-capture.md`, section 14). *S6 note (2026-12-03), on
  the owner's ruling of that day (`origin/2026-12-03-s6-recheck-rulings.md`):*
  a Codex session whose file names a `cct-` provider and which has no
  stamp, a launch not matched, is refused by id, with `--llm` and without
  it, naming that provider: without the overlay Codex resumes a session on
  its own default provider and model, whatever it was started on
  (`verification/codex-capture.md`, section 5). A fork onto its target is
  the way on. A session Codex started on its own provider resumes natively,
  as before. *S6 note (2026-12-04), on the owner's ruling of that day:* a
  `cct-` id that no catalog binding has is refused as well, the refusal
  adding that a provider of the user's own is resumed with plain
  `codex resume <id>`.
  *S7 note (2026-12-01):* for Pi an exact id is a full session id after
  `--session`; `--continue`, `--resume` (the picker), and a `--session` or
  `--fork` value that is not a full id (Pi completes a prefix itself,
  section 12) are what Claude Code's `--continue` and picker are, refused
  with `--llm` and run with the notice without it. `--fork <id>` is the
  fork. Pi resumes the session `--session-id` names when one has that id
  (section 4), so a `--session-id` naming a stamped session is a resume by
  its id; any other is refused with `--llm`.
  *S8 note (2026-12-02):* for Kiro an exact id is a full session id after
  `--resume-id`, a UUID or a v3 session's `sess_<uuid>`; `-r`/`--resume`
  and the picker (`--resume-picker`, or
  `--list`) are what Claude Code's `--continue` and picker are, refused with
  `--llm` and run with the notice without it. Kiro has no fork, so a resume
  with another target is refused, and the way out is a new session. On the
  owner's ruling of that day a restored resume passes the target's
  `--model`, since Kiro switches a resumed session's model only when told
  (`verification/kiro-capture.md`, section 3).
- **FR-19 Restored target is re-resolved.** A restored stamp goes
  through the same resolver and compatibility gate as a fresh `--llm`.
  A launch-identity digest that differs from the stamp's (another
  provider, endpoint, protocol, auth header, model, credential name
  or mode, or quirk) is refused with exit 3 and no flag bypasses it.
  An options-digest change (a tuning key) is reported in the notice
  and allowed. An evidence-digest change alone (harness or rule
  version) only degrades the state to `unverified`, which
  `--allow-unverified` may bypass. *S4 note (2026-11-25):* until S3
  builds the gate, the checks are a fresh launch's static refusals
  (FR-12): `--allow-unverified` does not exist yet, and an
  evidence-digest change refuses nothing. `cct llm sessions` says, for
  each stamp, whether a resume by its id would pass them now. *S3 note
  (2026-11-26):* S3 builds the gate under the owner's ruling of that
  day (FR-13's amendment). A restored target whose only change is a
  newer harness launches with FR-12's notice. An options-digest change,
  which the identity check allows, and a rule-version change read
  `unverified`, which the gate refuses unless `--allow-unverified`.

### Adapter contracts

- **FR-20 Claude Code.** With `--llm`: `ANTHROPIC_BASE_URL`;
  `ANTHROPIC_AUTH_TOKEN` or `ANTHROPIC_API_KEY` by `auth_header`
  (nothing for `none`); `ANTHROPIC_MODEL` set to the remote model;
  `ANTHROPIC_DEFAULT_OPUS_MODEL`, `ANTHROPIC_DEFAULT_SONNET_MODEL`,
  `ANTHROPIC_DEFAULT_HAIKU_MODEL` and `ANTHROPIC_SMALL_FAST_MODEL` set
  to the binding's `small_fast_model` when given, else to the remote
  model, so alias and background requests do not leave the endpoint;
  the quirk `rejects-dynamic-tools` sets `CLAUDE_CODE_DISABLE_
  EXPERIMENTAL_BETAS=1`, `ENABLE_TOOL_SEARCH=false` and
  `DISABLE_FEEDBACK_COMMAND=1` and enters the launch-identity digest,
  retiring the #399 notice for selected launches. Binding keys:
  `small_fast_model`, `max_output_tokens`. Clear-list (FR-30):
  whichever of `ANTHROPIC_AUTH_TOKEN` / `ANTHROPIC_API_KEY` the
  binding does not set, `ANTHROPIC_CUSTOM_HEADERS`,
  `CLAUDE_CODE_USE_BEDROCK`, `CLAUDE_CODE_USE_VERTEX`,
  `CLAUDE_CODE_USE_FOUNDRY`, `CLAUDE_CODE_USE_ANTHROPIC_AWS`, their
  `ANTHROPIC_*_BASE_URL` companions and `ANTHROPIC_DEFAULT_MODEL`.
  Claude Code's documentation says a settings-file `env` block wins
  over a shell export; B's capture establishes whether that also
  overrides the child environment, and if it does the adapter reads
  the user and project settings files for conflicting `env` keys (by
  name, never values) and refuses the launch naming them. No file
  overlay. The launcher parses `--llm <target>`, `--llm=<target>` and
  `--allow-unverified` before its forward-unknown-flags rule. Minimum
  version: the one the #399 work pinned for the retry behaviour. The
  adapter is implemented in slice B after B's capture; until then a
  `claude-code` launch **with `--llm`** refuses with "adapter not
  implemented", and a launch without `--llm` is untouched. *Amended
  2026-11-25, S4, plan amendment 4:* the capture is re-run on the
  installed `claude` by `verification/capture-claude.sh`, which stamps
  the CLI version; `verification/claude-code-session-capture.md` is its
  record for 2.1.332. The 30 `CLAUDE_CODE_*` variables it finds that
  2.1.329 did not carry (31 strings; the other is a fragment of a
  regular expression) stay off the clear-list (FR-30, D-S4-env). *S4
  note (2026-11-25):* the minimum version is 2.1.305, the version PR
  #425 (the #399 work) recorded for the retry behaviour, and nothing
  enforced: from it Claude Code can retry a request without tool search
  after a 400 or 422 (its MCP documentation, "Tool search through an
  LLM gateway"). It is the rule table's `min_version`, from rule version
  2. No launch is refused on it before S3's gate: it sets the
  compatibility state that `cct llm compatibility`, `cct doctor` and a
  session's stamp show. *S3 note (2026-11-26):* the gate refuses a
  `claude` older than the minimum, or missing, as `unavailable` (FR-12).
- **FR-21 Codex.** With `--llm`: `--model <remote>` and `-c`
  overrides that define `model_provider = cct-<binding>` and the
  `model_providers.cct-<binding>` table (`name`, `base_url`,
  `env_key = <credential_env>`, `wire_api` by protocol) — names and
  URLs only, no secret — plus the credential in the child environment
  (D10). Binding keys: `reasoning_effort`. The adapter's first task is
  a capture against the installed CLI that proves nested `-c` keys,
  `wire_api` values, `--profile` layering, `codex resume` and the
  effective-model field of `exec --json`; the rule table is amended
  from that capture, never from memory. If the capture disproves
  nested `-c`, the slice stops and the owner rules on a profile-file
  overlay; there is no silent fallback. Codex has no CCT launcher
  today; the slice adds `adapters/codex/bin/codex-code` with the same
  `--llm`, native passthrough, stamp, exact-id resume and byte-for-
  byte native contract (FR-17–19, FR-27). Clear-list (FR-30):
  `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `CODEX_HOME` overrides and the
  provider-switch variables the capture identifies. Until the slice
  lands a `codex` launch with `--llm` refuses with "adapter not
  implemented". *S6 notes (2026-11-30), on the owner's rulings of that
  day (`origin/2026-11-30-s6-rulings.md`):* `codex-code` puts the
  overrides right after `codex`, ahead of the user's arguments and
  subcommand, and the capture shows Codex honouring them there for `exec`
  and `exec resume`, and in its TUI for a new session, `resume <id>` and
  `fork <id>` (`verification/codex-capture.md`, section 8). Nothing is
  written for Codex, so the plan's `overlay` is empty and its `argv`
  holds the overrides. Beside `--llm` it refuses an argument that would
  change the model or provider (`-m`, `--oss`, `--local-provider`,
  `--remote`, a `-c` of `model`, `model_provider` or `model_providers.*`),
  `-C`/`--cd`, which would move the session away from its stamp's project,
  a subcommand that starts no session, and a `-c` after the subcommand:
  Codex then drops every `-c` given before it, the overrides' included
  (section 15). The user's `CODEX_HOME` is used. Clear-list, under
  D-S4-env: `CODEX_API_KEY` for a binding with no credential, since with
  no `env_key` Codex sends it to the endpoint as its Bearer token, and
  nothing for one with a credential, whose named variable Codex sends
  instead; `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_ORGANIZATION` and
  `OPENAI_PROJECT` never reach the endpoint (sections 7 and 13). The probe (FR-15)
  for Codex runs `codex exec --json --ephemeral`, every `-c` of its own
  beside the overrides, before `exec`, with the guard as
  `-c hooks.PreToolUse` under `--dangerously-bypass-hook-trust` and `-c
  features.hooks=true`, with the user's `CODEX_HOME`: the user's own
  enabled hooks run unreviewed for that run, and the guide says so. Codex
  has no turn limit, so the guard stops it past four tool calls in a run,
  each of the probe's two runs counted on its own, and the probe records
  the stop as the turn limit, `unverifiable`, as ruled for Claude Code on
  2026-11-28 (`verification/codex-probe-capture.md`). *Note on #560's
  review (2026-12-01):* the hook sees every tool Codex 0.147.0 can run
  for the endpoint: its shell as `Bash`, also when called from the
  code-mode `exec` it offers its own models, `view_image`, `update_plan`
  and an MCP server's tools; it offers no `apply_patch`, `write_stdin`
  reaches only a process an allowed command left running, and the canary's
  leaves none (`verification/codex-capture.md`, section 16). *S6 notes
  (2026-12-03), on the owner's rulings of that day
  (`origin/2026-12-03-s6-recheck-rulings.md`):* a launch that starts a
  session names the provider `cct-<binding>-<launch id>` (FR-17's note of
  that day); a resume and the probe keep `cct-<binding>`, and Codex
  resumes on either id. codex-cli 0.147.0 reads
  `/etc/codex/requirements.toml`, whose keys `allow_managed_hooks_only` and
  `feature_requirements` may keep the guard from running; not exercised,
  since it is a system file, and the guide says so. A test whose guard did
  not run is `unverifiable`, never a pass.
- **FR-22 Pi.** With `--llm`: `--provider cct-<binding> --model
  <remote>` against a provider entry CCT supplies. How the entry is
  supplied is decided by the slice's first task, a capture comparing
  (a) a launch-scoped agent-directory overlay (`PI_CODING_AGENT_DIR`)
  that preserves or link-binds the user's sessions, auth, settings and
  extensions, and (b) a persistent merge into the user's `models.json`
  with an ownership manifest, collision refusal when the key exists
  and is not CCT-owned, locking, same-directory atomic replacement,
  permission preservation, symlink refusal and recovery. The overlay
  is preferred if the capture proves Pi behaves identically (D11,
  deferred). Binding keys: `thinking`. `apiKey` is `$<credential_env>`
  interpolation; the value is in the child environment only. Without
  `--llm` the launcher does not open `models.json` or set
  `PI_CODING_AGENT_DIR`. Clear-list (FR-30): Pi's built-in provider
  credential variables and `PI_CODING_AGENT_DIR`, as the capture
  enumerates them. The slice carries the stamp, exact-id resume and
  native contracts (FR-17–19, FR-27); until it lands a `pi` launch
  with `--llm` refuses with "adapter not implemented".
  *S7 notes (2026-12-01), on the owner's rulings of that day
  (`origin/2026-12-01-s7-rulings.md`):* D11 is a one-launch extension.
  `pi-code` puts `-e <runtime>/llm/provider.js --provider cct-<binding>
  --model <remote>` (and `--thinking <level>` when the binding sets one)
  ahead of the user's arguments, and the extension registers the provider
  from `CCT_PI_PROVIDER`, names and a URL as JSON: the id, `baseUrl`, Pi's
  `api` (the catalog's `openai-chat` is Pi's `openai-completions`),
  `apiKey` as `$<credential_env>`, the model, and the llm's `reasoning`,
  `input` and `context_window`. The extension removes the variable from
  its process once read. Nothing is written to the agent directory, and
  a `cct-<binding>` entry in the user's `models.json` does not redirect the
  launch (`verification/pi-capture.md`, section 9). Pi sends the key as
  `x-api-key` on Anthropic Messages and as a Bearer token on the OpenAI
  protocols, so an `x-api-key` endpoint on an OpenAI protocol is
  `unsupported`, and a Bearer endpoint on Anthropic Messages gets
  `authHeader: true`, which adds the Bearer token; Pi runs no model
  without a key, so an endpoint with no credential gets the placeholder
  `cct-no-credential`; a `managed` provider is `unsupported`. Binding keys:
  `thinking` (Pi's levels) and `max_output_tokens`, the registered model's
  `maxTokens`; a registered model has no default, and went out with no cap
  at all, so the extension gives it Pi's own, 16384 (section 10).
  Clear-list, under D-S4-env: `OPENAI_ORG_ID` and `OPENAI_PROJECT_ID` on
  the OpenAI protocols, which Pi sends to the endpoint as headers, and
  nothing else: no built-in provider's credential or base URL variable
  reaches a registered provider's endpoint (section 11), and
  `PI_CODING_AGENT_DIR` is the user's agent directory, which the ruling
  uses as it is. Without `--llm` the launcher passes no extension of the
  catalog's. The probe (FR-15) for Pi runs `pi -p --mode json
  --no-session` with the provider extension, the user's own extensions
  loaded as a launch loads them, and the guard as an extension of CCT's
  (`llm/guard.js`): it lets the canary's command through Pi's `bash` tool,
  blocks every other call (an error in its handler blocks the call too),
  and after four turns in which the endpoint asked for a tool (Pi retries
  a failed request as a run of its own, whose turns do not count) writes a
  marker and aborts the run, which the probe records as the turn limit,
  `unverifiable`. Pi exits 0 when the endpoint fails, so the probe reads
  the run's last message, whose `stopReason` is `error` and whose
  `errorMessage` starts with the status in the protocol's wording: `401
  <body>` on Anthropic Messages, `401: <error>` on Chat Completions, and
  `OpenAI API error (401): <error>` on Responses
  (`verification/pi-probe-capture.md`). *S7 notes (2026-12-04), on the
  owner's rulings of that day (`origin/2026-12-04-s7-review-rulings.md`):*
  `provider.js` records the target for its process, and CCT's child
  sessions (`agents/child-session.ts`) start a subagent of a `--llm`
  session on the same target: the extension, `--provider` and `--model`,
  the provider's JSON in the child's environment, and the credential's
  variable kept through the scrub; a manifest's own model is reported as
  not enforced. No production caller starts child sessions yet
  (`agents.subagents` is disabled). The guard writes `guard-loaded` when
  it loads, and a probe run without it is `unverifiable`, before any
  failure is decided. `pi-code` restores `set -u` once the libraries are
  loaded. A stamp records a `--session-dir` (`pi_session_dir`), where the
  session's file is looked for first; and a `--session` prefix without
  `--llm` that names one session alone, a stamped one, is a resume by
  its id, the full id passed to Pi (FR-18).
- **FR-23 Kiro.** A managed-model-only launcher `adapters/kiro/bin/
  kiro-code` (slice E): with `--llm`, `--model <llm.model>`; resume by
  `--resume-id`; the provider is `managed` with `credential_mode =
  "native"`, so CCT materializes nothing, and a headless run's
  `KIRO_API_KEY` is the user's own inherited variable, neither named
  in the catalog nor read by CCT. Its evidence follows the
  managed-harness contract in FR-15, and it carries the stamp,
  exact-id resume and native contracts (FR-17–19, FR-27); its
  clear-list is empty, since nothing is injected; until the slice
  lands a `kiro` launch with `--llm` refuses with "adapter not
  implemented". No endpoint, base URL, header or protocol is ever
  passed; a Kiro binding with an endpoint
  is `unsupported` by rule, and every harness list states that Kiro
  accepts no external endpoint. The slice's first task is a capture of
  the installed `kiro-cli` (model ids, `--model` on new and resumed
  sessions, session id discovery, headless output format); a Kiro
  launcher is not a Kiro adapter (rules, hooks, setup), which remains
  a separate decision. *S8 note (2026-12-02):* built as specified:
  `chat --model <llm.model>` after `kiro-cli`, nothing set or removed. On
  the owner's ruling of that day the launcher is
  `adapters/kiro/bin/kiro-code`, installed by `adapters/kiro/setup.sh`
  (`scripts/setup.sh --kiro`), and Kiro is a column of the feature
  catalogue, every feature classifying it (`unsupported` but the LLM
  catalog's `enforced`, and `neutral` for the three that run outside any
  adapter, as for every adapter); no Kiro rules, hooks or settings are
  installed (D12). The "adapter not implemented" refusal went with the slice.

### Project policy, routing, Studio, compatibility, state files

- **FR-24 Project restriction.** `.code-copilot-team/config.toml` may
  carry `[llm]` with `allowed` (string array of llm ids or
  `<llm>@<binding>` targets) only; any other key under `[llm]` is
  refused by name with the reason "projects restrict, never grant"
  (D13). An `allowed` list narrows `--llm` and restored stamps; it
  never selects a target. *Amended 2026-11-23, S5, plan amendments 1
  and 5:* the file is the project's committed `.cct.toml` (#460) only,
  at the git top level of the launch directory: never `.cct.local.toml`
  and never the legacy `.code-copilot-team/config.toml`. Claude Code
  launches read it as well as Pi: only its `[llm]` table, only for a
  `--llm` launch, through the resolver, so `cct harness explain`
  applies it too. The same table written another way (a dotted key or
  an inline table at the top of the file, an `[llm.<x>]` table) is
  refused by name rather than ignored. `pi-code` applies it when its
  `--llm` lands (S7); Pi's config lint accepts `llm.allowed` and
  reports any other `llm.*` key as an error.
- **FR-25 Routing migration (G).** A `[[profiles]]` entry may declare
  `llm = "<id>"` and `binding = "<id>"`; then `backend` is derived
  from the binding's harness and `provider`, `model`, `protocol`,
  `base_url`, `base_url_env`, `credential_env` and `credential_mode`
  are derived from the catalog, and any of those given explicitly
  alongside `llm` is refused as a conflict. Profiles without `llm`
  keep today's fields and semantics. The supervisor resolves through
  the same resolver, so routed, headless and interactive launches
  share the launch-identity digest; `routing_launch_env` journals the llm
  and binding ids.
  *S10 note (2026-12-03), on the owner's rulings of that day
  (`origin/2026-12-03-s10-rulings.md`):* built in
  `scripts/lib/routing-config.sh`, where the parser's last step derives
  an llm profile's fields from the catalog, as if written, so every
  reader of a profile sees one shape; `binding` is required beside `llm`;
  a binding on a harness routing does not launch (Kiro) is refused; the
  derived `data_policy` is the provider's (FR-2's S10 note), and a provider
  without one cannot back an llm profile. The identity tuple is the
  derived profile's, unchanged in shape. A routed llm profile launches
  through the launchers' `--llm <llm>@<binding>` (ruling 1): the build
  driver, delegate and reconcile run claude-code -p, pi-code -p (a resume
  by `--session`) and codex-code exec instead of the raw codex binary, and
  the supervisor wires no endpoint or credential itself; the launcher
  resolves, gates and stamps the session. The effective policy carries
  each llm profile's target and its compatibility state, the worktree's
  allow-list applied as it is at launch (FR-24), and selection skips one
  that is not `supported`, journaling why (ruling 2). The
  journal's `routing_launch_env` line and the attempt's started record
  carry the target and the launch-identity digest the stamp records; the
  catalog credential the child reads is scrubbed from its output. The
  routing probe runs an llm profile with `--llm`; a codex target, which
  the probe (claude-code or pi) cannot run, is unverifiable there, before
  any spend.
  *S10 review note (2026-12-06), on the owner's rulings of that day
  (`origin/2026-12-06-s10-review-rulings.md`):* the supervisor reads each
  llm profile's gate again before every selection, against the catalog
  parsed again then, so a target whose test is voided during a run (an
  edit of its model included) is skipped from then on, one tested meanwhile
  becomes eligible, and the launch identity it journals follows the edit; a
  catalog that has become invalid refuses every llm profile, and the other
  profiles keep routing. A profile whose catalog entry changes a field its
  identity tuple records (backend, provider, model, data_policy,
  credential, endpoint) is refused for the rest of the run, which keeps the
  record it started with (the owner's ruling of 2026-12-07). The probe scrubs the target's credential from what the
  child prints, as the supervisor's launch does, and removes the stamp the
  launcher writes for the probe's session. While any profile names an llm,
  a missing or invalid catalog fails the whole registry's validation, which
  stops routing for every profile; the routing guide says so.
- **FR-26 Studio (F).** Studio reads `cct llm list --json`,
  `compatibility --json` and `harness explain --json`, renders
  targets, states and the explained launch, edits non-secret catalog
  fields through the validator, and generates the id-only launch
  command for the user to run. Studio never reads or writes a
  credential and never spawns an **interactive harness session**;
  the headless benchmark steps the Session Analytics API already runs
  are unaffected. This narrows the issue's "start harness" to
  generating the command; it is recorded as a narrowing for the owner
  to approve (D14), with an amendment to #400's slice F text.
  *S9 note (2026-12-03), on the owner's rulings of that day:* the page is
  Studio's **LLMs** tab (ruling 4), beside Routing, which amends
  `specs/harness-studio-nav/` (FR-2, FR-3). Its server reads the three
  commands and `cct llm edit --json`, side by side, with a time limit, and
  shows the home directory as `~`; `cct harness explain` runs from a
  private empty directory, so no project's allow-list applies. The fields
  it edits are a provider's `display_name`, an llm's `model`,
  `context_window`, `reasoning` and `input`, and a binding's tuning keys
  (ruling 2): never an endpoint's URL or URL variable, a credential mode or
  variable, a provider's kind, or which llm or endpoint a binding uses. An
  edit goes through `cct llm edit` (ruling 3): only the edited lines
  change and comments stay; the result is validated on a private copy and
  replaced atomically through `cct-statefile.sh`, which also makes the CCT
  home 0700; the catalog keeps its mode; a catalog that changed since the
  hash the edit was made against is refused, checked again under the lock.
  The command to copy is `cct harness start <harness> --llm <target>`.
  The states shown are those Studio's server computes, in its own
  environment; the page says so.
  *S9 review note (2026-12-06), on the owner's rulings of that day
  (`origin/2026-12-06-s9-review-rulings.md`):* a refused save shows the
  command's own reason, since `cct llm edit` exits 3 both when the
  catalog changed and when it cannot be replaced (a symlinked catalog);
  the command and the API are unchanged. An edit that changes a target's
  launch identity (a model) or options (tuning keys) names each such
  target and what changed, `affected` in `--json`: its test no longer
  applies, and with a changed launch identity its stamped sessions
  refuse to resume (FR-13, FR-17). Studio shows the same after a save.
  Only the bindings that read an edited table have their digests
  computed. The cost of a page load (three commands, each asking every
  harness for its version) is left as it is, and the guide says a
  shared `CCT_HOME` becomes private to whoever edits first.
- **FR-27 Backward compatibility.** Every existing invocation of
  `claude-code`, `pi-code`, `cct start`, the supervisor and the
  benchmark backends without `--llm` is byte-for-byte unchanged in
  argv and environment; the provider-emit setup path and
  `providers.toml` are untouched; routing profiles without `llm`
  validate and execute as before. *S10 note (2026-12-03):* a registry with
  no profile that names an llm reads no catalog, and every existing
  profile keeps its fields, its identity tuple and its launch.
- **FR-28 Diagnostics and docs.** `cct doctor` gains an **LLM
  catalog** section (file state, validation, per-binding
  compatibility, records degraded by digest or rule changes).
  `docs/llm-catalog.md` is the user guide; `docs/llm-routing.md`
  gains the `llm =` reference form in G; the feature catalogue gains
  `llm-catalog` with the real harness reach and the Kiro limit; the
  template `shared/templates/llm/llms.toml.example` is installed by
  reference, never copied over an existing file.
- **FR-29 State files.** Compatibility records, stamps and ownership
  manifests live in private directories (`0700`) as `0600` files,
  written to a temporary file in the same directory and renamed into
  place under a lock (`flock` where available; otherwise a lock
  directory recording pid, host and timestamp, reclaimed when the
  host matches and that pid is gone, or, for a lock written by
  another host as on a shared home directory, only when it is older
  than ten minutes, with a test that a writer succeeds after the
  previous one was killed); a symlink at any path CCT writes is refused; an
  interrupted write leaves no partial file and no stale temporary
  file; readers tolerate a missing file and refuse a malformed one by
  name. Probe temporary directories are created with `mktemp -d` and
  removed on exit and on `INT`/`TERM`. *S2 departure (2026-11-23), for
  the owner's ruling:* `scripts/lib/cct-statefile.sh` uses the lock
  directory on every host, never `flock`: on a shared home directory a
  host holding `flock` and a host using the lock directory would not
  exclude each other. *S2 note (2026-11-24):* the lock is the
  directory's owner file, and exclusion is that file's exclusive
  creation (bash's noclobber, `O_EXCL`), never `mkdir`: on CI's Ubuntu
  26.04, whose `mkdir` is uutils coreutils 0.10.0, both of two
  simultaneous `mkdir`s of one directory succeeded in 14 to 26 of 50
  pairs.
- **FR-30 Competing variables cleared.** A selected launch removes
  from the child environment every credential, base-URL,
  custom-header and provider-switch variable of the harness that the
  plan does not itself set, so a credential nobody chose (a global
  `ANTHROPIC_API_KEY` beside a bearer-token binding, or the only
  credential present under `auth_header = none`) never reaches a
  process pointed at a third-party endpoint, and a global Bedrock,
  Vertex or Foundry switch cannot redirect the session away from the
  selected endpoint. Each adapter owns its clear-list (FR-20–23), the
  plan carries it as `env_clear`, `cct harness explain` prints it by
  name, and the stamp records the names cleared. The clear-list
  applies only when `--llm` is given; without it nothing is touched
  (FR-11). Removal uses `env -u` for each name, the primitive
  `pi-code`'s worktree hand-off already uses. Proof: the sentinel
  control in FR-15 and a launcher test that a planted ambient key and
  switch are absent from the stub harness's environment. *Ruled
  2026-11-25 by the owner (D-S4-env):* "CCT clears only environment
  variables for which executable evidence demonstrates that inherited
  state can override or alter the CCT-selected LLM target. Newly
  discovered Claude Code variables remain untouched until their
  semantics are demonstrated. Variable names or binary-string presence
  alone are not sufficient evidence." *#540 note (2026-11-30):* the 71
  older names are decided one at a time, each by a run of the real Claude
  Code against a stub (`verification/capture-claude-env.sh`, its record
  `claude-code-env-capture.md`), and `tests/test-llm-launch.sh` reads the
  record's decision lines and checks the launcher against them. Decided so
  far, on 2.1.332: `CLAUDE_CODE_EXTRA_BODY` is cleared on every selected
  launch (it replaced the selected model, with the
  `rejects-dynamic-tools` quirk's `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS`
  too; its other fields go with it, and the managed decision is inferred
  from the api runs); `ANTHROPIC_PROFILE` is kept on both: it does
  nothing on an api launch, where a credential is always set, and on a
  managed launch it is one of Claude Code's own sign-in forms, so an
  inherited profile deciding the session is what a profile is for (review
  of #563, 2026-12-01); `CLAUDE_CODE_API_BASE_URL` redirected nothing in
  either and is kept, its managed evidence covering the first connection
  only. *Batch 2 (account and identity):* `ANTHROPIC_CONFIG_DIR` is kept
  on both for the same reason as `ANTHROPIC_PROFILE` (its `active_config`
  picks the profile, which on a managed launch is the user's own login);
  `ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID`,
  `ANTHROPIC_WORKSPACE_ID`, `ANTHROPIC_SERVICE_ACCOUNT_ID`,
  `ANTHROPIC_SCOPE` and `CLAUDE_CODE_FEDERATION_CACHE_DIR` reached nothing
  on an api launch and are kept; on a managed one they are one of Claude
  Code's own sign-in forms and come before a stored login (the rule ID and
  organization ID together are enough), so they are kept as
  `ANTHROPIC_PROFILE` is (review of #564). *Batch 3 (bound to a provider
  switch):* the Claude Platform on AWS and Google Cloud, Bedrock, Vertex,
  Foundry and Mantle settings (17 names, listed in the record) are kept
  on both. The launch removes every provider switch; with none set they
  changed nothing on an api launch, and nothing at a managed launch's
  first connection. Each is read once its switch is on, which the record
  shows for each. *Batch 4 (Claude Code's own sign-in):* the 12 sign-in
  settings (listed in the record) are kept on both. Set together on an api
  launch, with a stored login present or not, they left the request, its
  credential and its headers as the baseline's and asked for no further
  host. Two of them are read, and both belong to the sign-in:
  `CLAUDE_CODE_CUSTOM_OAUTH_URL` (an approved endpoint adds its host to a
  stored login's session, any other value stops a managed session) and
  `CLAUDE_CODE_OAUTH_CLIENT_ID` (it is in the body of the refresh request).
  Both also act on an api launch whose stored login has expired, where
  Claude Code refreshes that login whatever the launch selected, so they
  decide where the login is refreshed, not where the request goes. With
  such a login, `USE_LOCAL_OAUTH` and the three `CLAUDE_LOCAL_OAUTH_*_BASE`
  names did not move the refresh (it still went to `platform.claude.com`,
  on an api and a managed launch), and a value outside the approved
  endpoints did not stop an api launch: the request went through and no
  refresh was attempted. The other ten showed nothing a headless run
  could read, and the record says so. *Batch 5 (host credentials, other services' endpoints, request shape
  and DNS):* `CLAUDE_CODE_SIMPLE` is cleared on a managed launch, where it
  left the stored login, an OAuth token and the settings file's key helper
  unused, and kept on an api launch, where it only narrows the tools
  offered. The 6 host credential settings and the 10 other-service
  endpoints are kept on both: set together they changed nothing on an api
  launch, and the record says which three of them a run reads.
  `CLAUDE_CODE_EXTRA_METADATA` is kept: it is written into the request's
  `metadata` and altered neither the target nor the model. `HOSTALIASES`,
  `LOCALDOMAIN` and `RES_OPTIONS` are kept as the user's own resolver
  settings. With the 14 proxy and TLS names kept by the ruling of
  2026-11-25, each of the 71 is decided.

## Constraints / What NOT to Build

- No universal proxy or gateway; CCT is not in the connection path.
- No "any LLM on any harness" claim anywhere; every harness list
  states protocols and the Kiro exception.
- No credential storage of any kind in v1: `credential_mode` is
  `env`, `native` or `none`. The value `keychain` is reserved and
  refused with the message "secure-store credentials are not
  implemented", so adding it later is not a schema change; this
  narrows the issue's "or a secure-store key" and is recorded for the
  owner, with an amendment to #400's credential sentence.
- No reuse of `--profile` for selection on any harness.
- No project-level default target, no project-level catalog entries.
- No Bedrock, Vertex or Foundry transports for Claude Code; the
  endpoint protocol set is the three the rule table names.
- No change to `providers.toml`, `provider-emit.sh` or peer-review
  dispatch; the overlap with the reviewer profile is recorded as
  follow-up, not solved here.
- No Kiro endpoint, key-forwarding or protocol configuration; no Kiro
  rules/hooks adapter in this feature (launcher only).
- No inferred bindings, no project-latest `--continue` restoration.
- No model capability discovery (`/models` listing) as evidence, and
  no declared quirk or flag as evidence.
- No Studio-spawned harness processes.
- No migration of `~/.code-copilot-team/` (that is #411); one
  user-home helper so #411 moves catalog, records and stamps together.

## Key Entities

| Entity | Identity | Owned by | Notes |
|---|---|---|---|
| provider | `providers.<id>` | catalog | `api` or `managed`; credential mode `env`, `native`, `none` |
| endpoint | `endpoints.<id>` | catalog | protocol, base URL, auth header, quirks |
| llm | `llms.<id>` | catalog | the `--llm` argument; remote or managed model id |
| binding | `bindings.<id>` | catalog | harness + llm + endpoint + harness keys; the stable key for records and stamps |
| rule table | `rule_version` | repo data file | protocols, quirks and required capabilities per harness |
| LaunchPlan | per launch | resolver | argv, env names/values, overlays, identity, two digests, state |
| probe record | `(harness, llm@binding)` | `llm-compat/` | `latest_attempt` and `latest_conclusive`, capability matrix, evidence digest |
| session stamp | `(harness, session-key)` | `llm-sessions/` | `attempted` → `established`; redacted provenance for exact resume |
| project policy | `[llm].allowed` | project config | restriction only |

## Decisions (ruled by the owner on 2026-11-10)

Recommendations revised after the two bundle reviews of 2026-11-10.
D1–D10 and D12–D15 were ruled on 2026-11-10 after five review rounds;
D11 is deferred to the Pi capture and ruled at slice D's Task 0, so the
spec gate does not wait on a capture nobody can run yet. **A deferred
ruling is a spec amendment, never a silent edit:** slice D's Task 0
records the capture under `specs/llm-catalog/verification/`, appends
the ruling to this section with its date and evidence, updates FR-22,
and writes a fresh origin-alignment record that the owner approves
before slice D builds; the approved spec's history stays in git.

- **D1 Slicing.** One spec bundle; one issue and one PR per
  increment A–G; #400 stays open as the umbrella and G's PR closes it
  only after A–F, Kiro and Studio included, are merged. Recommended.
  **Ruled 2026-11-10 by the owner: accepted as recommended.** Condition: every slice PR says "Part of #400"; only G's PR closes it.
- **D2 User home.** `~/.code-copilot-team/` for the catalog, the
  compatibility records and the stamps, through one helper so #411
  moves them together. Alternative: wait for #411. Recommended:
  proceed now. **Ruled 2026-11-10 by the owner: accepted as recommended.**
  *Amended 2026-11-14:* #411 landed before slice A started, so the home
  is `${CCT_HOME:-~/.cct}` through #411's resolver (FR-1 as amended).
- **D3 Three files.** `llms.toml` is new and separate; `routing.toml`
  references it in G; `providers.toml` stays the reviewer profile.
  Recommended: separate. **Ruled 2026-11-10 by the owner: accepted as recommended.**
- **D4 Parser.** Extract the line lexer of `routing-config.sh` into
  `scripts/lib/cct-toml.sh`, shared by both registries (bash 3.2).
  Alternatives: a second bash parser; Python `tomllib` (3.11+, which
  the launchers cannot assume). Recommended: extraction.
  **Ruled 2026-11-10 by the owner: accepted as recommended.** Condition: the extraction is its own commit with the existing routing-config tests passing unchanged.
- **D5 Bindings.** Explicit bindings only; `<llm>` resolves through
  the one explicit binding for `(harness, llm)`, `<llm>@<binding>`
  disambiguates. Inferred bindings were rejected in review because
  records and stamps need a stable binding key. Recommended:
  explicit only. **Ruled 2026-11-10 by the owner: accepted as recommended.**
- **D6 Probe reuse.** Share the canary primitives and the tri-state
  classification with `routing-probe.sh`; do not reuse routing's
  accounting, caps or state runner. Recommended. **Ruled 2026-11-10 by the owner: accepted as recommended.**
- **D7 Unverified launches.** Refuse by default; `--allow-unverified`
  launches with a notice, never records `supported`, and marks the
  stamp; `cct llm test` is the one exempt path, or no first record
  could ever exist. The earlier recommendation (launch with a notice)
  was withdrawn: a notice is not a gate. Recommended: refuse by
  default. **Ruled 2026-11-10 by the owner: accepted as recommended.**
  **Amended 2026-11-26 by the owner (S3, open decision 1,
  `origin/2026-11-26-s3-rulings.md`):** a target whose latest
  conclusive record passed launches with a notice when only the
  harness version is newer than that record's. A target never tested,
  one whose latest conclusive record failed, one whose launch identity,
  options or rule version changed, and a harness older than the
  record's are refused, as ruled.
- **D8 Endpoint quirks.** `quirks = ["rejects-dynamic-tools"]` on the
  endpoint drives the three #399 variables for selected launches and
  enters the launch-identity digest; the declaration is never evidence; the
  #399 notice stays for native launches. Recommended.
  **Ruled 2026-11-10 by the owner: accepted as recommended.**
- **D9 Session keys.** The launcher generates the session id and
  passes `--session-id` for Claude Code and Pi; stamps start as
  `attempted`; bare `--continue` and the interactive picker stay
  native. Project-latest restoration was withdrawn: the harness's
  "most recent" and CCT's "most recent stamp" are different sets.
  Recommended. **Ruled 2026-11-10 by the owner: accepted as recommended.**
  *S4 notes (2026-11-25):* the owner ruled that day that CCT owns the
  session identity: it generates the UUID, stamps the attempted launch
  before Claude Code runs, and passes `--session-id` itself; the cmux
  wrapper's own injection is not relied on. So a `--session-id` given
  with `--llm` is refused, and the refusal says to drop it: it could
  name an existing session, whose stamp would be replaced before Claude
  Code refused the id. Accepted by the owner 2026-11-25. The safety of a
  new session's stamp rests on Claude Code refusing an id of its own
  beside `--resume` or `--continue` unless `--fork-session` is given
  (the capture's sections 7 and 8): the id a launch generates can never
  name a session that is resumed.
- **D10 Codex overlay form.** `-c` overrides (names and URLs, no
  secret, nothing to clean up), adopted only after the capture proves
  nested keys on the installed CLI; a disproving capture stops the
  slice for a ruling, with no silent profile-file fallback.
  Recommended. **Ruled 2026-11-10 by the owner: accepted as recommended.**
- **D11 Pi overlay form.** Deferred to the capture in FR-22
  (launch-scoped agent-directory overlay versus owned merge); the
  overlay is preferred if it preserves Pi behaviour. The earlier
  "merge a `cct-` key" recommendation was withdrawn: it assumed
  ownership of a key the user may already own. **Deferred to slice
  D's capture; ruled at that slice's Task 0, not here.** **Ruled
  2026-12-01 by the owner, at S7's Task 0: a one-launch extension**
  (`pi -e`) that registers `cct-<binding>` from names and a URL in the
  environment, the user's agent directory used as it is. The capture
  showed the overlay working, but Pi rewrites `auth.json` when it
  refreshes an OAuth token and locks it beside the path it is given, so
  an overlay's linked `auth.json` is not locked against a native session;
  the owned merge writes the user's file. Evidence:
  `origin/2026-12-01-s7-rulings.md`, `verification/pi-capture.md`
  (sections 4, 8 and 9); FR-22's S7 notes.
- **D12 Kiro.** In scope as a managed-model-only launcher (FR-23) in
  slice E, after a capture of the installed CLI; a Kiro rules/hooks
  adapter remains a separate decision. The earlier deferral was
  withdrawn because #400 names Kiro selection explicitly. The ruling
  here is scope only; model ids, resume and headless details come from
  slice E's capture. Recommended. **Ruled 2026-11-10 by the owner: accepted as recommended.**
  *S8 note (2026-12-02):* the capture ran with the owner's own login, on
  the owner's word (`verification/capture-kiro.sh`), and
  `origin/2026-12-02-s8-rulings.md` records the five rulings it left open.
- **D13 Project policy.** `[llm].allowed` only. Recommended.
  **Ruled 2026-11-10 by the owner: accepted as recommended.**
- **D14 Studio.** Edits non-secret fields, explains, generates the
  id-only command; never spawns a harness. This is a narrowing of the
  issue's "start harness" and needs the owner's explicit approval.
  Recommended: approve the narrowing. **Ruled 2026-11-10 by the owner: accepted as recommended.**
  *S9 note (2026-12-03):* the owner ruled which fields, how they are
  written and where the page lives (`origin/2026-12-03-s9-rulings.md`,
  rulings 2 to 4; FR-26's S9 note). "Never spawns a harness" holds: the
  commands Studio runs ask each harness for its version and nothing else.
- **D15 Unified entry.** `start` and `exec` semantics defined in A
  (FR-6); `cct start --llm` for Claude Code from B; `cct harness
  start <harness>` and `cct harness exec` with F. Recommended.
  **Ruled 2026-11-10 by the owner: accepted as recommended.**
  *S9 note (2026-12-03):* built as FR-6's S9 note says; for Claude Code,
  exec's `--shell direct` is the owner's ruling 1 of that day.

## Success Criteria

The issue's acceptance criteria, each with the proof this bundle
requires:

| Issue criterion | Proof |
|---|---|
| Omitting `--llm` leaves each harness's native configured behaviour unchanged | Launcher suites diff argv and environment of a stub harness with and without the feature code; mutation test on the FR-11 guard |
| No secret in argv, generated commands, shell history, logs, multiplexer commands or provenance | Stub cmux/tmux capture the typed command; stub harness dumps argv and env; every capture, record and stamp is grepped for the planted secret |
| An incompatible pair is refused before the harness starts, with a reason | Stub harness records whether it ran; exit 3 and message asserted for each refusing state, and for `unverified` without the escape hatch |
| Every supported pair has a behavioral probe that fails when tool-call or protocol support is removed | Stub gateway switches (FR-15 negative controls) flip each capability check and the state to `incompatible`; a timeout or auth rejection leaves `latest_conclusive` untouched; the owner-run capture repeats the switches behind the real harness |
| Direct, cmux/tmux, headless and routed launches resolve the same identity | One resolver; the suite compares the launch-identity digest across the four paths (routed path in G) |
| A resumed session cannot silently switch provider or model | FR-18 exact-id cases, FR-19 launch-identity refusal that no flag bypasses, and the explicit native behaviour of bare `--continue` |
| Project configuration restricts but cannot introduce credentials or redefine a target | FR-24 refusals by name |
| (FR-10) The typed command cannot be hijacked by a project path | Hostile-path tests: spaces, quotes, newlines, `$( )`, `;`; no second command runs |
| (FR-15) The first probe can run and the probe cannot hang | `unverified` → `supported` regression; watchdog test with a hanging mock harness → `unverifiable`, no orphan process |
| Kiro never advertises arbitrary endpoint support | Rule-table test, launcher refusal of any endpoint-bearing binding, and a doc grep guard |
| Interactive and automated routing paths stamp the same identity | G: supervisor journal and launcher stamp compared by launch-identity digest |
| Existing wrapper invocations without `--llm` remain backward compatible | FR-27 byte-for-byte assertions in the launcher, supervisor and benchmark suites |

Plus: `cct llm validate` on the shipped example exits 0; every CLI
command's `--json` validates against `shared/schemas/llm-catalog-
cli.schema.json`; FR-29 is proven with an interrupted write, a
symlinked path, a concurrent-writer test and a stale-lock recovery
test; a planted path token is absent from every artifact; the test-count pins and
`docs/repo-structure.md` move together; `validate-spec.sh
--feature-id llm-catalog` and the origin gate pass before each
slice's PR.

## Out of scope, unchanged

Peer-review provider dispatch; benchmark backend selection; Session
Analytics ingestion of stamps (a follow-up can read `llm-sessions/`);
the home-directory migration (#411); a Kiro rules/hooks adapter;
secure-store credentials; Bedrock/Vertex/Foundry; Studio-spawned
sessions; identity-safe bare `--continue`.
