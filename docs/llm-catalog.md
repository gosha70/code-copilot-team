# The LLM catalog and `--llm`

Pick the LLM for one session when you start it, from a catalog of named targets in `${CCT_HOME:-~/.cct}/llms.toml`, so no provider, credential or model variable is ever exported in a shell.

```bash
cct llm list                       # the targets, and whether each can launch
cct harness explain claude-code --llm deepseek   # what that launch would set and remove
cct llm test deepseek              # run Claude Code on it once; a launch needs this to pass
cct start --llm deepseek .         # this session only, on DeepSeek
cct start --llm opus .             # this session only, on Anthropic
cct start .                        # unchanged: Claude Code as you configured it
```

`cct start` passes its arguments to the `claude-code` launcher, so `claude-code --llm <target> [path]` is the same thing. Headless runs take it too: `cct start --llm deepseek -p "…"`.

The catalog is specified in [#400](https://github.com/gosha70/code-copilot-team/issues/400). Claude Code, Codex, Pi and Kiro take `--llm`; [Codex](#codex), [Pi](#pi) and [Kiro](#kiro) have sections of their own, and a routing profile can name a target too ([In routing](#in-routing)).

## Why not environment variables

Claude Code reads its endpoint, credential and model from the environment of its own process. Exporting them in a shell profile configures every session started from any shell: sessions meant for Anthropic are routed to the other provider, the `Opus`, `Sonnet` and `Haiku` aliases point at its models, a session made with one provider is resumed against another, and tuning chosen for one model applies to all of them.

`--llm` sets those variables in the one process that becomes `claude`, and removes the competing ones from it. Nothing is exported, and nothing a shell exports can redirect a selected session.

## Set it up

```bash
mkdir -p ~/.cct
cp shared/templates/llm/llms.toml.example ~/.cct/llms.toml    # from your checkout
$EDITOR ~/.cct/llms.toml
cct llm validate
cct llm list
cct llm test <target>        # once per target, before its first launch
```

A credential stays where it is: export the key itself (`export DEEPSEEK_API_KEY=…`) in your shell profile, and name that variable in the catalog. A key on its own routes nothing. Remove any `ANTHROPIC_BASE_URL`, `ANTHROPIC_AUTH_TOKEN`, `ANTHROPIC_MODEL` or `ANTHROPIC_DEFAULT_*_MODEL` export from your profile: those are what the catalog replaces.

After pulling a version that has `--llm`, refresh the installed launcher once: `./scripts/setup.sh --sync --claude-code`.

## The file

Four kinds of table. The file is strict: an unknown table, key or value is refused by name, with its line.

```toml
schema_version = 1

# who serves a model, and how you sign in
[providers.deepseek]
display_name = "DeepSeek"
kind = "api"
credential_mode = "env"
credential_env = "DEEPSEEK_API_KEY"

# where it is reached, and how it is called
[endpoints.deepseek]
provider = "deepseek"
protocol = "anthropic-messages"
base_url = "https://api.deepseek.com/anthropic"
auth_header = "bearer"
quirks = ["rejects-dynamic-tools"]

# a model; its id is what --llm takes
[llms.deepseek]
provider = "deepseek"
model = "deepseek-chat"

# run this llm on this harness, through this endpoint
[bindings.deepseek-claude]
harness = "claude-code"
llm = "deepseek"
endpoint = "deepseek"
```

An id is letters, digits, `_` and `-`. The grammar is the routing registry's: `key = value` with double-quoted strings, integers, booleans and single-line arrays of strings, and comments on lines of their own (a comment after a value or a table header is refused).

### `[providers.<id>]`

| Key | Value |
|---|---|
| `kind` | `api`: reached at an endpoint you name. `managed`: the harness signs in itself (Claude Code's own login). |
| `credential_mode` | For `api`: `env` (a credential in an environment variable) or `none` (a local server that takes none). For `managed`: `native`. |
| `credential_env` | With `env`: the **name** of the variable that holds the credential. Never the value; a value that looks like a credential is refused. |
| `display_name` | Optional. Shown in the launch notice. |
| `data_policy` | Optional: `approved-cloud` or `local-only`, routing's vocabulary. A routing profile that names one of this provider's llms takes it, and needs it ([In routing](#in-routing)). |

### `[endpoints.<id>]`

| Key | Value |
|---|---|
| `provider` | An `api` provider. |
| `protocol` | `anthropic-messages`, `openai-chat` or `openai-responses`. Claude Code speaks only `anthropic-messages`, and Codex only `openai-responses`; a binding to another one is refused at launch. Pi speaks all three. |
| `base_url` or `base_url_env` | Exactly one. An absolute `http(s)` URL with no user, query or fragment, or the name of a variable that holds one. |
| `auth_header` | `bearer` or `x-api-key` for a provider with a credential; `none` for one without. |
| `quirks` | Optional. `["rejects-dynamic-tools"]` for an endpoint that rejects Claude Code's dynamic tool blocks (DeepSeek answers 422 `unknown variant tool_definition`; vLLM 0.28.1rc1 answers 400 `Unexpected item type in content.` to a `tool_reference` block): tool search, experimental betas and the feedback command are turned off for sessions on it. |

### `[llms.<id>]`

| Key | Value |
|---|---|
| `provider` | The provider that serves it. |
| `model` | The model id the provider expects. For Claude Code a `[1m]` suffix asks for 1M-context handling, as it does in `/model`. |
| `context_window`, `reasoning`, `input` | Optional descriptions (an integer, a boolean, `["text", "image"]`). `cct llm test` checks thinking and images when they are declared, and a Pi launch describes the model to Pi with them; Claude Code and Codex launches do not read them. |

### `[bindings.<id>]`

| Key | Value |
|---|---|
| `harness` | `claude-code`, `codex`, `pi` or `kiro`. Kiro serves its own models and takes no endpoint: see [Kiro](#kiro). |
| `llm` | The model to run. |
| `endpoint` | Required for an `api` provider's model; not accepted for a `managed` one. |
| `small_fast_model` | Optional, Claude Code only. The model for Claude Code's small, fast requests (the `Haiku` alias). Without it every alias is the main model. |
| `max_output_tokens`, `auto_compact_window`, `reasoning_effort` | Optional tuning for sessions on this binding. A `codex` binding takes `reasoning_effort` alone, a `pi` binding `max_output_tokens` and `thinking`, and a `kiro` binding none. |
| `thinking` | Optional, Pi only: its thinking level, `off`, `minimal`, `low`, `medium`, `high`, `xhigh` or `max`. |

`--llm <llm>` uses the one binding the llm has for the harness. When it has several, name one: `--llm <llm>@<binding>`. A binding is never guessed.

## What a selected launch sets and removes

For an `api` endpoint:

| Set | From |
|---|---|
| `ANTHROPIC_BASE_URL` | the endpoint |
| `ANTHROPIC_AUTH_TOKEN` or `ANTHROPIC_API_KEY` | the credential variable, by `auth_header`. With `none`, a placeholder token, so Claude Code never falls back to its own login and sends that to the endpoint. |
| `ANTHROPIC_MODEL`, `ANTHROPIC_DEFAULT_OPUS_MODEL`, `ANTHROPIC_DEFAULT_SONNET_MODEL`, `ANTHROPIC_DEFAULT_FABLE_MODEL` | the model |
| `ANTHROPIC_DEFAULT_HAIKU_MODEL`, `ANTHROPIC_SMALL_FAST_MODEL` | `small_fast_model`, else the model |
| `CLAUDE_CODE_DISABLE_EXPERIMENTAL_BETAS`, `ENABLE_TOOL_SEARCH`, `DISABLE_FEEDBACK_COMMAND` | the `rejects-dynamic-tools` quirk |
| `CLAUDE_CODE_MAX_OUTPUT_TOKENS`, `CLAUDE_CODE_AUTO_COMPACT_WINDOW`, `CLAUDE_CODE_EFFORT_LEVEL` | the binding's tuning keys |

Every alias is set so that a subagent or a background request asking for `sonnet` or `haiku` stays on the endpoint you chose.

For a `managed` provider only `ANTHROPIC_MODEL` and the tuning are set, and the gateway variables above are removed instead, so the session is Anthropic's even from a shell configured for a gateway. `ANTHROPIC_API_KEY`, `CLAUDE_CODE_OAUTH_TOKEN` and the other forms of Claude Code's own credentials are left alone there: they are how Claude Code itself signs in. `ANTHROPIC_PROFILE` and `ANTHROPIC_CONFIG_DIR` (the store whose `active_config` picks a profile) are left alone too: they are other ways Claude Code signs in. An inherited profile decides where a managed session signs in, the profile's own `base_url` included. `CLAUDE_CODE_SIMPLE` is removed there: inherited, it puts Claude Code in its bare mode, which uses neither your stored login, `CLAUDE_CODE_OAUTH_TOKEN` nor a settings file's `apiKeyHelper`, so the session is not logged in. An `api` launch keeps it. If you sign in with an API key and want that mode, pass `--bare` to the launch.

Removed from every selected launch: the credential variable the binding does not use, `ANTHROPIC_CUSTOM_HEADERS`, `ANTHROPIC_DEFAULT_MODEL`, `CLAUDE_CODE_SUBAGENT_MODEL`, `CLAUDE_CODE_EXTRA_BODY` (Claude Code merges it into every request body, so a `model` field in it replaces the model you selected; its other fields are dropped with it, and no binding key sets them yet), the Bedrock, Vertex, Foundry and other provider switches with their base URLs, `CLAUDE_CODE_USE_GATEWAY`, `ANTHROPIC_UNIX_SOCKET`, and any of the three tuning variables the binding does not set.

Removed from a launch on an `api` endpoint as well, Claude Code's own credentials in every form it reads: `CLAUDE_CODE_OAUTH_TOKEN`, `CLAUDE_CODE_OAUTH_REFRESH_TOKEN`, `CLAUDE_CODE_GATEWAY_TOKEN`, the file-descriptor forms `CLAUDE_CODE_OAUTH_TOKEN_FILE_DESCRIPTOR`, `CLAUDE_CODE_API_KEY_FILE_DESCRIPTOR` and `CLAUDE_CODE_GATEWAY_TOKEN_FILE_DESCRIPTOR`, and the workload-identity token, `ANTHROPIC_IDENTITY_TOKEN` and `ANTHROPIC_IDENTITY_TOKEN_FILE`. They are for Anthropic: when no other credential is set, Claude Code sends its login token, and a key or token handed over by file descriptor, to whatever base URL it is given, and with a federation rule it posts the identity token to that base URL's token endpoint.

Every other variable Claude Code reads is left alone until a test shows it altering the selected target, and a name in the binary is not a test. `specs/llm-catalog/verification/claude-code-env-capture.md` records the ones decided so far, from `capture-claude-env.sh`. `ANTHROPIC_PROFILE`, `ANTHROPIC_CONFIG_DIR` and `CLAUDE_CODE_API_BASE_URL` stay on both kinds of launch: none redirected an `api` launch, and on a managed one the profile and the store that picks it are Claude Code's own sign-in, and the base URL changed nothing at its first connection. So do the workload identity federation settings (`ANTHROPIC_FEDERATION_RULE_ID`, `ANTHROPIC_ORGANIZATION_ID`, `ANTHROPIC_WORKSPACE_ID`, `ANTHROPIC_SERVICE_ACCOUNT_ID`, `ANTHROPIC_SCOPE`) and `CLAUDE_CODE_FEDERATION_CACHE_DIR`: on an `api` endpoint the launch's credential wins and none of them reached the endpoint, and on a `managed` launch they are another way Claude Code signs in. They come before a stored login there: with `ANTHROPIC_FEDERATION_RULE_ID` and `ANTHROPIC_ORGANIZATION_ID` both inherited and no identity token, the session asks for one instead of using your login. The 17 settings that belong to a provider switch (the AWS, Google Cloud, Vertex and Foundry keys, projects, regions and `CLAUDE_CODE_SKIP_*_AUTH`, named in that record) stay too: the launch removes the switches, and with none set they changed nothing on an `api` launch, and nothing at a `managed` launch's first connection. So do the 12 settings for Claude Code's own sign-in (`CLAUDE_CODE_CUSTOM_OAUTH_URL`, `CLAUDE_CODE_OAUTH_CLIENT_ID`, the SDK host and session token settings, `CLAUDE_LOCAL_OAUTH_*_BASE` and the rest, named in that record): set together on an `api` launch they left the request and its credential as they were. Two are read, the custom OAuth endpoint and the OAuth client ID, and they decide where an expired stored login is refreshed, which the launch does not select; a custom endpoint outside Claude Code's approved ones stops a `managed` session, but not an `api` launch with an expired stored login, which goes through without a refresh. With such a login, `USE_LOCAL_OAUTH` and the three `CLAUDE_LOCAL_OAUTH_*_BASE` names did not move the refresh. The other ten showed nothing a headless run could read, and the record says so. The last of the variables stay on both kinds of launch, except `CLAUDE_CODE_SIMPLE` on a `managed` one, as above: the settings for credentials a host supplies, the endpoints of other services (remote control, artifacts, memory, feature flags), `CLAUDE_CODE_EXTRA_METADATA` (it is written into the request's `metadata` and cannot change the model), and the resolver settings `HOSTALIASES`, `LOCALDOMAIN` and `RES_OPTIONS`, which are your own network settings. So are the proxy and TLS settings, which a launch has always left alone.

A command the launcher types into a new cmux workspace or tmux session carries only the launcher, the target and Claude Code's own flags. The launcher runs again inside that pane, and the credential is read there.

## See a launch before it runs

```bash
cct llm show deepseek                            # one llm, and what each of its bindings would launch
cct harness explain claude-code --llm deepseek   # the launch plan: what it sets and removes, by name
cct llm list --json                              # every cct llm command, and explain, takes --json
```

`cct harness explain` asks the resolver the launcher itself uses, so what it prints is what a launch with that target does: each variable it sets, a credential with the variable it is copied from and whether that is set, each variable it removes, the state, and why a launch would be refused (exit 3). No value is ever printed: an endpoint is shown as its origin (`scheme://host[:port]`), and a credential as its variable's name.

It also prints three digests:

- **catalog:** changes when anything declared for the target changes, a display name included;
- **launch identity:** changes only when what the launch executes as changes: the endpoint's full URL (its path too, which is never shown), the protocol, the auth header, the credential's variable and mode, the model, the quirks;
- **options:** the tuning keys (`small_fast_model`, `max_output_tokens`, `reasoning_effort`, `auto_compact_window`).

Compatibility records and session stamps are keyed on them. `shared/schemas/llm-catalog-cli.schema.json` describes the `--json` output. When a command cannot answer (a usage error, no catalog, a catalog with violations, `show` naming an llm the catalog does not define, `compatibility` or `test` unable to read its rule table or resolve its target, or `test` refusing a target or unable to run its probe), `--json` still prints the envelope, with an `error` field and nothing else, and exits as the text form does. A usage error's envelope has no `catalog`, and its `command` is null when no command was recognized.

## Start any harness the same way

`cct harness start <harness>` and `cct harness exec <harness>` start a session through that harness's installed launcher, with or without `--llm`:

```bash
cct harness start claude-code --llm deepseek ~/projects/my-app   # as cct start: this terminal, or the saved tmux
cct harness start codex --llm gpt-coder                          # codex-code, in this terminal
cct harness exec claude-code --llm deepseek .                    # claude in this shell, never in a pane
```

`start` lets the launcher choose where the session runs, as `cct start` does: Claude Code's runs in the terminal you are in (inside cmux or tmux, in it; in a tmux session when tmux is the saved backend; in a new cmux workspace only with `--shell cmux`), and `codex-code`, `pi-code` and `kiro-code` run in the terminal you are in. `exec` runs the session in this shell and never in a multiplexer. For Claude Code it passes `--shell direct`, which runs claude in the current shell; a headless `-p` run, which opens no pane, is passed as it is, and a `--shell` of your own is refused. Every other argument goes to the launcher as you wrote it, and the launcher checks the target as it always does. Both run the installed launchers (`./scripts/setup.sh --<harness>`), never a checkout's copy.

## Change a field

`cct llm edit` changes the catalog's non-secret fields in place. Studio's LLMs tab edits the catalog through it.

```bash
cct llm edit                                                 # the fields it changes, their values, the catalog's sha256
cct llm edit llms.deepseek.model=deepseek-v4                 # change one
cct llm edit bindings.deepseek-claude.max_output_tokens=     # an empty value removes an optional field
```

It changes a provider's `display_name`; an llm's `model`, `context_window`, `reasoning` and `input` (`input=text,image`); and a binding's tuning keys, those its harness takes. It never changes an endpoint's URL or URL variable, a credential mode or variable, a provider's kind, or which llm or endpoint a binding uses: whatever decides where a request or a credential goes, you edit by hand. Only the edited lines change, and every comment stays. The edited catalog is checked by `cct llm validate` first, and nothing is written when it has a violation (exit 1). The file is replaced atomically, under the lock CCT's other files use, and keeps its mode. The CCT home is made private (0700), as CCT keeps its own directories; when `CCT_HOME` points at a directory you share with others, the first edit makes it private to you. `--expect <sha256>` refuses the edit when the catalog changed since you read that hash (exit 3), as Studio does; without it, the edit is checked against the catalog as the command read it. A catalog that is a symbolic link, or in a directory that is one, is refused (exit 3, saying so).

An edit that changes a target's launch identity (an llm's `model`) or its options (a binding's tuning keys) names each such target and what changed. Its test no longer applies, so it is `unverified` and a `--llm` launch of it is refused (unless `--allow-unverified`) until `cct llm test` passes again. With a changed launch identity, the sessions stamped on it before the edit refuse to resume; with changed options, they resume with the new ones. Studio says the same after a save.

## Compatibility

```bash
cct llm compatibility                  # every target's state, and why
cct llm compatibility deepseek --json  # one target (its claude-code binding), with its evidence
cct doctor                             # its "LLM catalog" section shows the same
```

Each target is in one of five states:

- **supported:** its latest conclusive test passed every capability the binding needs, and nothing has changed since but, at most, a newer `claude`. The reason says so when the test ran on an older one.
- **unverified:** it was never tested, or something changed since its test. The reason says what changed: the launch identity, the options, the version of `claude` (an older one than the test's, or one that cannot be read), or the rule version.
- **unavailable:** its credential or base URL variable is not set, or `claude` is not installed or older than the rule table's minimum, 2.1.305.
- **unsupported:** `claude` cannot speak the endpoint's protocol or honour a quirk it declares. The rules are data, in `shared/llm/compat-rules.json`, with a version.
- **incompatible:** its latest conclusive test failed.

The state is computed from the catalog, the rule table, the environment and the test records in `${CCT_HOME:-~/.cct}/llm-compat/`, and nothing is sent anywhere. A test that could not reach a verdict, for example one that timed out, never replaces a conclusive result. A rule table or a record that cannot be read refuses a `--llm` launch, naming the file.

### Testing a target

```bash
cct llm test deepseek          # the capabilities, the outcome, and the state that follows
cct llm test deepseek --json
```

`cct llm test` runs `claude` once, headless, on the target, with the environment a launch of it gets, and records what each capability did: `pass`, `fail`, `unverifiable` (it could not tell) or `not_applicable`. Claude Code is asked to run one script through its Bash tool, the only command the test allows it, and to answer one line: a marker, a token from a system prompt it was given, and what the script printed. The endpoint answers as the model, so a command of its own asked for in the same tool call is refused, and the test fails. Your own permission rules still apply, as in a launch, so the test also gives Claude Code a hook that blocks every tool call but that script's, whatever those rules allow; any other call the endpoint asks for fails the test, refused or not. Whatever turns Claude Code's hooks off turns that one off too, so `cct llm test` refuses, naming the cause, when your settings file sets `disableAllHooks`, or when `CLAUDE_CODE_SIMPLE` or `CLAUDE_CODE_SAFE_MODE` is set in its `env` block or in your environment. A `managed` target's launch removes `CLAUDE_CODE_SIMPLE`, so one in your environment does not count there, for the test or for the routing probe of a `--llm` profile. `--without-guard` runs it anyway, unguarded, with a warning. It does not read managed settings. From that run it checks the credential, the model the endpoint reports, streaming, the system prompt, the tool call and its result, its own output, a clean exit, and the binding's `max_output_tokens` when it sets one. When the llm declares `reasoning = true`, it checks that thinking came back; when it declares `input = ["text", "image"]`, a second run sends a small image and asks its colour.

A run that passed or failed is conclusive and decides the state. A credential the endpoint refused, a timeout, a crash, an answer that cannot be read, or an error that does not say the request was malformed (an exhausted balance, an unknown model) is recorded, says so, and decides nothing; but a command beyond the test's own that the endpoint asked for before any of these still fails the test. A model name the endpoint reports that holds the requested one as whole parts, as `opus` resolves to `claude-opus-4-8-20261001`, passes, and the record keeps that name; a later test that reports another passes too, and says the alias moved. `octopus-7` does not hold `opus` that way and fails; an empty name decides nothing. Each run also ends after four turns (`--max-turns 4`; the test needs two), so an endpoint that keeps asking for tools stops after a few requests; that stop decides nothing, but a capability that already failed, such as a command beyond the test's own, still fails the test. A Claude Code that refuses that option before it starts runs the test without it, and says so, and `--json` gives `turn_limit` as `null` instead of `4`. Each run is cut off after 120 seconds (`CCT_LLM_PROBE_TIMEOUT_SEC`), Claude Code's whole process group with it, and its scratch directory is removed, also when you interrupt it. The record holds no credential: the reply it keeps has the credential, the endpoint's path, the scratch directory and your home directory taken out. An `unsupported` or `unavailable` target is refused before anything runs, as a launch would be, and so is a test that a settings file's `env` block would redirect (see [Refusals](#refusals)). `cct llm test` exits 0 when the target passed, 1 when it did not, and 3 when it was refused.

### Launches need a passing test

A `--llm` launch, and a resume that restores a session's target, go ahead only when the target is `supported`. Otherwise they are refused before Claude Code starts, with exit code 3 and the way out:

| State | The launch |
|---|---|
| `supported` | goes ahead |
| `supported`, tested on an older `claude` | goes ahead, with a notice naming both versions and the `cct llm test` that tests it again |
| `unverified` | refused: test it with `cct llm test`, or add `--allow-unverified` to launch it untested, with a notice that its session's stamp records |
| `incompatible` | refused; `--allow-unverified` does not apply. Fix the endpoint or the binding, then test it again |
| `unavailable`, `unsupported` | refused, with the reason |

A newer `claude` keeps a passing test, because Claude Code updates often; anything else that changes since the test, including a tuning option or the rule table, needs a new one. The launcher that opens a new cmux workspace or tmux session checks before it opens it, and the launcher in the new pane checks again in that pane's own environment.

## A project's allow-list

A project can narrow which targets `--llm` may use on it, in its committed `.cct.toml`:

```toml
[llm]
allowed = ["deepseek", "opus@opus-claude"]
```

An entry is an llm id, which allows each of its bindings, or `<llm>@<binding>`, which allows that binding only. A target the list does not name is refused with exit 3, and `allowed = []` allows none. The list only restricts: any other key under `[llm]`, or the same table written another way (`llm.allowed = [...]` or `llm = {...}` at the top of the file, an `[llm.<x>]` or `[[llm]]` table), is refused by name, because a project never chooses a model for you. A quoted name (`["llm"]`) is the same table.

Write the list on one line, as above: double-quoted entries separated by commas, with no trailing comma and no comment after it. It is the only form a launch reads. Any other is refused, and the refusal shows this one: a list over several lines, a trailing comma, single-quoted entries, a quoted `"allowed"`. The header is `[llm]`, alone on its line or followed by a comment; spaces inside the brackets or a quoted name are the same header. Any other header naming the table, such as `[llm] x`, is refused too. `bash scripts/validate-cct-config.sh .cct.toml`, run from your checkout, reports another key under `[llm]` as an error. It reads the file as Pi does, so it passes some forms of the list that a launch refuses, such as a trailing comma or single-quoted entries.

It is read from `.cct.toml` at the project root, the git top level of the launch directory. When git names none, the directory's own `.cct.toml` applies, and so does that of the nearest directory at or above it holding `.git`, if there is one: git may be refusing a work tree there, and a project only restricts, so both lists apply. It is read from there only: never from `.cct.local.toml`, so a personal file cannot change what the team committed, and never from the legacy `.code-copilot-team/config.toml`. Only the `[llm]` table is read, so the rest of the file never affects a launch, and a launch without `--llm` reads none of it. The one exception is a line that begins like a header for the table: it is read as one wherever it is, even inside a value written over several lines, which Pi does not read either. A `.cct.toml` that cannot be read, or a project directory that cannot be searched for one, refuses a `--llm` launch: a restriction that cannot be read is never taken as none. `cct harness explain` applies the same list, from the current directory's project or the one `--project <dir>` names.

## Refusals

Each happens before Claude Code starts, with exit code 3 and the reason.

| Refused | Because |
|---|---|
| unknown llm or binding; several bindings and no `@<binding>` | the target does not name one binding |
| `unsupported` | the endpoint speaks a protocol Claude Code does not |
| `unavailable` | the credential variable is not set, the base-URL variable is unset or holds a refused URL, or `claude` is missing or older than 2.1.305 |
| `unverified`, unless `--allow-unverified` | no test of the target has passed, or something changed since it did; see [Launches need a passing test](#launches-need-a-passing-test) |
| `incompatible` | the target's latest conclusive test failed |
| the catalog is missing or not valid | the violations are listed |
| a settings file sets an endpoint, credential, model, switch or quirk variable of the launch | Claude Code applies a `settings.json` `env` block over the environment it is started with, so the selection would be undone. Remove the key from the `env` block. |
| a tmux session for the project already exists | attaching would not apply the selection |
| a project path, a forwarded flag or the launcher's own path that holds a control character (a newline, a tab, an escape), when the launch has to type a command into a new pane | a control character must never be typed into a pane. Start from inside a cmux or tmux pane, where nothing is typed. Printable non-ASCII is not refused. |
| a resume that would change a session's target; `--continue` or the picker with `--llm`; `--session-id` with `--llm` | see [Sessions and resuming](#sessions-and-resuming) |

One thing in a settings file is said and not refused: `CLAUDE_CODE_MAX_OUTPUT_TOKENS`, `CLAUDE_CODE_AUTO_COMPACT_WINDOW` or `CLAUDE_CODE_EFFORT_LEVEL` in an `env` block. Tuning does not change which target a session reaches, so the launch goes ahead with a notice, and the settings file's value is the one the session uses, also when the binding sets its own.

## Providers

- **Anthropic.** A `managed` provider: `kind = "managed"`, `credential_mode = "native"`, an llm whose `model` is an alias or a model id, and a binding with no endpoint.
- **DeepSeek.** Its Anthropic-compatible endpoint, `auth_header = "bearer"`, and the `rejects-dynamic-tools` quirk.
- **Ollama.** It serves the Anthropic Messages API itself: `base_url = "http://localhost:11434"`, `credential_mode = "none"`, `auth_header = "none"`.
- **vLLM.** A build that serves the Anthropic Messages API (`/v1/messages`) is reached directly: `base_url` is the vLLM server's own origin, `credential_mode = "none"`, `auth_header = "none"`, and the `rejects-dynamic-tools` quirk. Run [the trailing-system test](dgx-spark/setup-cookbook.md#the-test-that-decides-whether-you-can-drop-the-bridge) against your build first: one that fails it answers HTTP 200 with the tool call as text, and belongs behind a gateway.
- **OpenAI and anything else that speaks only OpenAI's protocols.** Claude Code needs a gateway in front that translates to Anthropic Messages; the endpoint in the catalog is that gateway. [The DGX Spark cookbook](dgx-spark/setup-cookbook.md) sets one up with the LiteLLM proxy.
- **Kiro.** A `managed` provider for the `kiro` harness alone: `kind = "managed"`, `credential_mode = "native"`, an llm whose `model` is a Kiro model id, and a binding with no endpoint. See [Kiro](#kiro).

The example file has a target for each.

## Sessions and resuming

The endpoint is fixed for the life of a session. Switching provider means starting another session with another `--llm`; inside a session `/model` switches only among that endpoint's models.

A `--llm` launch gives its session an id, which it prints at start, and records the target under that id before Claude Code runs. The record (a stamp) is a private file in `${CCT_HOME:-~/.cct}/llm-sessions/claude-code/`, with names and digests only, never a credential. Resume the session by that id:

```bash
cct start --resume <session-id>                              # on the target it was started with, said at start
cct start --resume <session-id> --llm deepseek               # the same, when deepseek is that target
cct start --resume <session-id> --fork-session --llm opus    # a new session from it, on another target
cct llm sessions                                             # the sessions, and whether each can be resumed now
```

A resumed target is resolved again, as for a new launch. These are refused, before Claude Code starts, with exit code 3:

| Refused | Because |
|---|---|
| `--resume <id> --llm <target>` naming a target other than the session's | it would switch the session's model; the refusal names both targets |
| `--resume <id>` after the target's launch identity changed (its endpoint, protocol, auth header, model, credential or quirks) | the same. A change of tuning only is said, and the target, now untested, needs a new test or `--allow-unverified`, as for a new launch |
| `--resume <id> --llm <target>` for a session with no stamp | the target it was started with is unknown. Resume it without `--llm`, or fork it |
| `--llm` with `--continue` (also beside `--resume <id>`: Claude Code acts on `--continue` first), with `--resume` and no id, or with a session's name instead of its id | Claude Code picks the session, so the selection would be ignored or would switch that session's model |
| `--llm` with `--from-pr` or `--teleport` | Claude Code finds that session for itself, the same way |
| a single-dash cluster in which `c` is a letter of its own, such as `-cd` or `-pc` | Claude Code reads it letter by letter, so that `c` is `--continue`, refused as above. In `-dc` or `-rc`, `c` is the value of the letter before it |
| `--resume <id>` of a stamped session, without `--llm`, beside any of these | Claude Code would resume another session, on the target restored for this one |
| `--llm` with `--session-id` | the launcher chooses the session's id; drop `--session-id` |

The launcher reads the arguments as Claude Code reads them:
- **A letter that takes a value** takes the rest of its cluster, or the next argument. `-pr <id>` and `-pr<id>` are `-p --resume <id>`, a resume of that session, while `-rp` is a resume by the name `p`.
- **An option that requires a value** takes the next argument, whatever it is. In `--append-system-prompt --resume <id>`, `--resume` is the system prompt and the id is the prompt, so the session is a new one. With `--llm` it gets a new stamp, and the session named there is left as it was.

Without `--llm`, `--continue` and the picker work as before; where stamps exist, they print a note that they check no target. A session started without `--llm` resumes as it always has, and a fork without `--llm` is a new session that runs as any other launch without it.

`/resume` inside a session can open a stamped session on the current session's target, which the launcher can't check: it runs only at launch. To keep a stamped session on its own target, resume it from the shell with `--resume <id>`.

`cct llm sessions` lists the stamped sessions, newest first: each one's id, target, model, state, project, and whether a resume by its id would go ahead now, with the reason when it would not. `--project <dir>` shows only the sessions started in that directory, and `--harness <h>` another harness's (Claude Code's, [Codex's](#codex-sessions), [Pi's](#pi-sessions) and [Kiro's](#kiro-sessions) are stamped). A session is `attempted` until Claude Code's own transcript for it records a reply; it is then `established`, with the model that reply names. An API error, which Claude Code also records in the transcript, is not a reply, and neither is the history a fork copies from its source. `--json` prints the same, with the stamps' directory.

## Codex

`codex-code` is the launcher for the Codex CLI. Without `--llm` it runs `codex` with your arguments, unchanged. With `--llm <target>` the session runs on a catalog target:

```bash
./scripts/setup.sh --codex                           # installs codex-code in ~/.local/bin (CCT_BIN_DIR moves it)
cct harness explain codex --llm gpt-coder            # the arguments the launch would pass
cct llm test gpt-coder --harness codex               # run Codex on it once; a launch needs this to pass
codex-code --llm gpt-coder                           # an interactive session on it
codex-code --llm gpt-coder exec "fix the failing test"   # the same, headless
```

A `codex` binding needs an endpoint that speaks `openai-responses`, the only protocol Codex speaks, with `auth_header = "bearer"` or `"none"`; an `x-api-key` endpoint and a `managed` provider are `unsupported` (for Codex's own login, run `codex` itself). Its one tuning key is `reasoning_effort`.

Codex reads its provider from its configuration, so a launch passes the target as overrides right after `codex`, ahead of your own arguments: `-m <model>`, `-c model_provider=cct-<binding>`, and that provider's table, `-c model_providers.cct-<binding>.base_url=…`, `.env_key=<the credential's variable>` and `.wire_api="responses"`, plus `-c model_reasoning_effort=…` when the binding sets one. Codex reads the credential from your own variable, which is named, never copied. The base URL is on Codex's command line, so the process list (`ps`) shows it while Codex runs, a `base_url_env`'s value too; the catalog refuses a URL that carries userinfo, a query or a fragment, so no credential travels in it. Nothing is written to Codex's configuration. One variable is removed, for a binding with no credential (`auth_header = "none"`): `CODEX_API_KEY`, which Codex would otherwise send to that endpoint as its token. With these overrides `OPENAI_API_KEY`, `OPENAI_BASE_URL`, `OPENAI_ORGANIZATION` and `OPENAI_PROJECT` never reach the endpoint, and with a credential named, neither does `CODEX_API_KEY` (`specs/llm-catalog/verification/codex-capture.md`, sections 7 and 13). A launch that starts a session, new or forked, names its provider `cct-<binding>-<launch id>` instead, so that the session records which launch started it ([Codex sessions](#codex-sessions)); a resume keeps `cct-<binding>`. The provider ids `cct-…` are the launcher's: keep them out of your own `config.toml`.

Refused for Codex as well, before it starts, with exit code 3:

| Refused | Because |
|---|---|
| `-m`, `--model`, `--oss`, `--local-provider` or `--remote`, or a `-c`/`--config` of `model`, `model_provider` or `model_providers.*`, in any form | it would change the model or provider the target selects |
| a `-c`/`--config` after the subcommand (`exec -c …`) | Codex then drops every `-c` given before the subcommand, the selection's included. Put yours before it: `codex-code --llm <target> -c key=value exec …` |
| `-C`/`--cd` | the session's stamp names the directory `codex-code` runs in; `cd` there instead |
| a subcommand other than `exec`, `resume` and `fork`, or `--help` and `--version`, with `--llm` | they start no session; run them without `--llm` |
| `resume <id>` or `exec resume <id>`, without `--llm`, of a session started on a catalog target (its file names a `cct-` provider) that has no stamp | without the overlay Codex resumes a session on its own default provider and model, whatever it was started on (`codex-capture.md`, section 5). Fork it onto its target: `codex-code --llm <target> fork <id>`, which names a provider of its own. A `cct-` id that no catalog binding has may be a provider of your own: resume that session with plain `codex resume <id>` |

### Testing a Codex target

`cct llm test <target> --harness codex` runs `codex exec --json` once on the target, as a launch would, in a scratch directory, without writing a session file. As for Claude Code, Codex is asked to run one script and answer one line, and a hook blocks every tool call but that script's. Codex runs a hook it has not reviewed only under `--dangerously-bypass-hook-trust`, so the test passes it, and `-c features.hooks=true` keeps hooks on when your `config.toml` turns them off. **For that run, any hook enabled in your own Codex configuration runs too, without its trust review.** The test says so before it starts. A managed `/etc/codex/requirements.toml` may keep the hook from running all the same: Codex 0.147 reads keys there such as `allow_managed_hooks_only` and `feature_requirements` (not tried here, since it is a system file). A test whose hook did not run cannot pass, as below.

Codex has no turn limit of its own, so the hook also counts the tool calls and stops Codex after four in a run (the test needs one); that stop decides nothing, but a capability that already failed still fails the test. Codex never shows the model the endpoint reports, and no Codex setting puts an output cap on a request, so `model_identity` and `limit_controls` are `not_applicable` for Codex. A canary script that ran with no call in the hook's log means the hook did not run, and such a test never passes. `--without-guard` is Claude Code's alone. Every other rule of [Testing a target](#testing-a-target) and [Launches need a passing test](#launches-need-a-passing-test) is the same.

### Codex sessions

Codex names a session itself, and no option names it for it. So a `--llm` launch records its target under a launch id of its own, which it prints, before Codex runs, and the record is matched to the session Codex started at the next resume or `cct llm sessions --harness codex`: by the provider id the launch named, `cct-<binding>-<launch id>`, and the directory, which Codex writes in its session file (`$CODEX_HOME/sessions/…/rollout-…-<id>.jsonl`; `specs/llm-catalog/verification/codex-provider-id-capture.md`). An interactive session's file is written at its first message, which may come long after another launch, and it is still its own launch's. Every session recorded under a launch's own provider id is that launch's: a second conversation inside one interactive session is stamped too, since an interactive launch stays open for later ones, while an `exec` launch, which runs one session, is settled once its session is stamped. A launch stamped by an earlier `codex-code`, whose session records `cct-<binding>`, is matched by the start time instead, from its stamp up to the next launch of its binding in that directory, and claims a session only when that session is the one that fits it and no other launch fits it too; when two sessions fit such a launch, neither is claimed, and `cct llm sessions --harness codex` lists that launch as ambiguous. The session is `established` once its file holds a reply, with the model its turn was set to. A fork's file opens with its source's history, so a reply copied from there is not the fork's: a fork is `established` by its own first reply. An `exec --ephemeral` run saves no session, so it is not recorded at all.

Once a launch's Codex process has ended and a match finds no new session for it, the launch is settled, and later matches no longer read the session files since its day. One that never started a session stays listed, as ended. A launch stays open when its end can't be proven: it ran on another host, in another container or under another `CODEX_HOME`, `ps` doesn't answer, its session folders could not be read completely, or it was stamped by an earlier `codex-code`. A fresh home with no `sessions` folder yet reads as an empty scan.

```bash
codex-code resume <session-id>                     # on the target it was started with, said at start
codex-code exec resume <session-id> "carry on"     # the same, headless
codex-code --llm gpt-coder fork <session-id>       # a new session from it, on a target of your choice
cct llm sessions --harness codex                   # the sessions, the launches not matched yet, and whether each can resume
```

The rules of [Sessions and resuming](#sessions-and-resuming) apply, in Codex's words: `resume --last`, `exec resume --last`, `fork --last`, the resume picker and a session's name are refused with `--llm`, because Codex picks the session; without `--llm` they run, with a note where stamps exist. A session started on a catalog target that has no stamp (an earlier launch's ambiguous match, or a stamp that is gone) is refused by its id, with `--llm` and without it, and a fork onto its target is the way on. Resuming a session by its id inside Codex's TUI can't be checked, as with `/resume` in Claude Code.

## Pi

`pi-code` is the launcher for the Pi coding agent. Without `--llm` it runs `pi` with CCT's runtime extension and your arguments, as before. With `--llm <target>` the session runs on a catalog target:

```bash
./scripts/setup.sh --pi                          # installs pi-code in ~/.local/bin, and its runtime in ~/.cct/pi/
cct harness explain pi --llm gpt-coder           # the arguments the launch would pass
cct llm test gpt-coder --harness pi              # run Pi on it once; a launch needs this to pass
pi-code --llm gpt-coder                          # an interactive session on it
pi-code --llm gpt-coder -p "fix the failing test"   # the same, headless
```

Pi speaks all three protocols; the catalog's `openai-chat` is what Pi calls `openai-completions`. On the OpenAI protocols Pi sends the credential as a Bearer token, so an `x-api-key` endpoint there is `unsupported`. On Anthropic Messages it sends it as `x-api-key`, and an endpoint with `auth_header = "bearer"` gets it as a Bearer token too: the key then goes in both the `Authorization` and the `x-api-key` header of every request, so whatever logs either header there sees it. An endpoint with no credential gets the placeholder key `cct-no-credential`, because Pi runs no model without a key. A `managed` provider is `unsupported`: for a login of Pi's own, run `pi` itself. A `pi` binding takes two tuning keys: `max_output_tokens`, the output cap of every request (Pi's own default, 16384, without it), and `thinking`, Pi's thinking level, passed as `--thinking`.

A launch registers the target as a provider for that launch alone, with an extension: `-e <runtime>/llm/provider.js --provider cct-<binding> --model <model>` go ahead of your own arguments. The extension reads the provider from `CCT_PI_PROVIDER`, which holds names and a URL, never a credential: Pi reads the key from your own variable, named there as `$VAR`. The extension removes `CCT_PI_PROVIDER` from Pi's process once read, so no command Pi runs inherits it. CCT's subagents, its Pi child sessions (`agents.subagents`, not enabled yet), run on the same target when they start under such a launch: the child loads the extension, runs on the target's provider and model, and keeps the target's credential variable through its environment scrub; a subagent's own model is not applied there, and is reported as not enforced. Nothing is written to your Pi agent directory, and a `cct-<binding>` entry in your own `models.json` does not redirect the launch (`specs/llm-catalog/verification/pi-capture.md`, section 9). On an OpenAI protocol two variables are removed, `OPENAI_ORG_ID` and `OPENAI_PROJECT_ID`, which Pi would send to the endpoint as the `OpenAI-Organization` and `OpenAI-Project` headers; no other credential or base URL variable reaches the endpoint (section 11). The provider ids `cct-<binding>` are the launcher's: keep them out of your own extensions.

Refused for Pi as well, before it starts, with exit code 3:

| Refused | Because |
|---|---|
| `--provider`, `--model`, `--models` or `--api-key` | it would change the provider, model or key the target selects |

### Testing a Pi target

`cct llm test <target> --harness pi` runs `pi -p --mode json --no-session` once on the target, as a launch would, in a scratch directory, without saving a session. As for Claude Code, Pi is asked to run one script and answer one line. A second extension of CCT's is the guard: it lets that script's command through Pi's `bash` tool and blocks every other tool call, and Pi blocks a call whose handler fails, too. The guard leaves a marker when it loads: a run without it was never guarded, and the test is unverifiable, neither a pass nor a fail. **Your own Pi extensions load for that run, as they do in a launch.**

Pi has no turn limit of its own, so the guard also counts the turns in which the endpoint asks for a tool, and ends the run after four (the test needs one); Pi's own retries of a failed request do not count. That stop decides nothing, but a capability that already failed still fails the test. Pi records only the model it was set to, never the one the endpoint reports, so `model_identity` is `not_applicable` for Pi. `limit_controls` compares the output tokens Pi reports with the binding's `max_output_tokens`. Pi exits 0 when the endpoint fails, so the test reads the failure from the run's last message. `--without-guard` is Claude Code's alone. Every other rule of [Testing a target](#testing-a-target) and [Launches need a passing test](#launches-need-a-passing-test) is the same.

### Pi sessions

As for Claude Code, a `--llm` launch chooses its session's id, passes it as `--session-id`, records the target under it before Pi runs, and prints it. The session is `established` once Pi's session file for that id (`~/.pi/agent/sessions/<project>/<time>_<id>.jsonl`, or under `PI_CODING_AGENT_SESSION_DIR`, or under the `--session-dir` the launch was given, which the stamp records) holds a reply, with the model its turn was set to. A fork's file begins with its source's entries, so a fork is `established` by its own first reply, not by one it copied. `--no-session` saves nothing, so it gets no stamp.

```bash
pi-code --session <session-id>                     # on the target it was started with, said at start
pi-code --llm gpt-coder --fork <session-id>        # a new session from it, on a target of your choice
cct llm sessions --harness pi                      # the sessions, and whether each can be resumed now
```

The rules of [Sessions and resuming](#sessions-and-resuming) apply, in Pi's words: `--continue`, `--resume` (the picker), and `--session` or `--fork` with anything but a full session id (Pi completes a prefix itself) are refused with `--llm`, because Pi picks the session; without `--llm` they run, with a note where stamps exist, except a `--session` prefix that names one session alone, a stamped one, which is resumed by its full id on its target. Pi resumes the session `--session-id` names when one has that id, so the id of a stamped session there is a resume by its id, with or without `--llm`; any other `--session-id` is refused with `--llm`, because the launcher chooses the id. Resuming a session inside Pi can't be checked, as with `/resume` in Claude Code.

## Kiro

`kiro-code` is the launcher for the Kiro CLI. Without `--llm` it runs `kiro-cli` with your arguments, unchanged. With `--llm <target>` a Kiro session runs on a catalog target:

```bash
./scripts/setup.sh --kiro                            # installs kiro-code in ~/.local/bin (CCT_BIN_DIR moves it)
cct harness explain kiro --llm kiro-sonnet           # the arguments the launch would pass
cct llm test kiro-sonnet --harness kiro              # run Kiro on it once; a launch needs this to pass
kiro-code --llm kiro-sonnet                          # an interactive session on it
kiro-code --llm kiro-sonnet --no-interactive "fix the failing test"   # the same, headless
```

Kiro serves its own models under its own login, so a `kiro` binding names an llm of a `managed` provider (`kind = "managed"`, `credential_mode = "native"`) and no endpoint; a binding with an endpoint is `unsupported`. The llm's `model` is one of the ids `kiro-cli chat --list-models` lists, such as `claude-sonnet-4.5`, or `auto`, Kiro's own router. A `kiro` binding takes no tuning key. Log in with `kiro-cli login` first, as for `kiro-cli` itself.

A launch passes `chat --model <model>` right after `kiro-cli`, ahead of your own arguments; a `chat` of your own is folded into the launch's. Nothing else is passed: no variable is set or removed, nothing is written to Kiro's settings or agents, and a `KIRO_API_KEY` you use for headless runs stays yours, never read by CCT.

Refused for Kiro as well, before it starts, with exit code 3:

| Refused | Because |
|---|---|
| `--model` | it would change the model the target selects |
| a subcommand other than `chat`, `--help`, `--version`, `--list-models`, `--list-sessions`, `--delete-session` or `--sessions` (the session dashboard), with `--llm` | they start no session; run them without `--llm` |
| `--cloud` or `--repo` | the session runs in a cloud sandbox, which this machine never sees |

### Testing a Kiro target

`cct llm test <target> --harness kiro` runs `kiro-cli chat --no-interactive` once on the target, as a launch would, in a scratch directory. **Kiro has no endpoint a test could stand in for, so each test sends real prompts to Kiro's service under your login,** and it says so before it starts. Not logged in (`kiro-cli whoami` fails and `KIRO_API_KEY` is not set), the test stops before anything is sent, and is recorded as `unavailable`, which decides nothing. As for Claude Code, Kiro is asked to run one script and answer one line. The guard is an agent of the test's own, `cct-probe`, in the scratch directory's `.kiro/agents/`, run with `--agent cct-probe`: its preToolUse hook lets that script's command through Kiro's shell tool, under either of the tool's names (`shell`, `execute_bash`), and blocks every other tool call. Kiro prints each command it runs, so a test in which a command ran that the hook never let through decides nothing: the guard was not watching. The test runs Kiro's v2 engine (`--agent-engine v2`), the one a headless run uses and the one the guard was captured on. Kiro has no option that saves no session, so the test deletes the one it saved for its scratch directory afterwards (`kiro-cli chat --delete-session`), and no other: your cloud sessions, which Kiro lists from any directory, are left alone. One it cannot delete is named, with the command that removes it.

Kiro has no turn limit of its own, so the hook also counts the tool calls and stops Kiro after four (the test needs one); that stop decides nothing, but a capability that already failed still fails the test. Headless Kiro prints only its answer, and records only the model it was set to, so `model_identity` and `streaming` are `not_applicable` for Kiro, and the test checks the tool call and its result, its own output and a clean exit. A model id Kiro does not offer fails the test: Kiro says the model is not available. Any other error of Kiro's own is recorded and decides nothing. `--without-guard` is Claude Code's alone. Every other rule of [Testing a target](#testing-a-target) and [Launches need a passing test](#launches-need-a-passing-test) is the same.

### Kiro sessions

Kiro names a session itself, and no option names it for it. So, as for Codex, a `--llm` launch records its target under a launch id of its own, which it prints, before Kiro runs, and the record is matched to the session Kiro started at the next resume or `cct llm sessions --harness kiro`: by the directory, the start time and the model, which Kiro writes in its session file. On its v2 engine, which runs headless sessions, that is `~/.kiro/sessions/cli/<id>.json`, with each turn's model; on its v3 engine, Kiro 3.8's default for an interactive session, it is `~/.kiro/sessions/<…>/sess_<id>/session.json`, with only the model the session is set to now. A launch claims a session only when that session is the one that fits it and no other launch fits it too; when two sessions fit one launch, neither is claimed, and `cct llm sessions --harness kiro` lists that launch as ambiguous. Kiro records nothing a launch can choose, so the start time decides, from a launch's stamp up to the next launch of its binding in that directory: a session whose recorded start comes after a later launch of the same target falls in that launch's window, and with that launch's own session neither is claimed. (Codex's sessions are matched by a provider id of each launch's own instead.) A launch that no session fits yet is listed as well, and so is one whose v3 session had its model changed inside Kiro before it was matched. The session is `established` once its messages hold a reply, with the model of its last turn (on v3, the model it is set to): Kiro records the model it was set to, never the one its router chose, so a target on `auto` shows `auto`.

```bash
kiro-code --resume-id <session-id>                                 # on the target it was started with, said at start
kiro-code --resume-id <session-id> --no-interactive "carry on"     # the same, headless
cct llm sessions --harness kiro                                    # the sessions, the launches not matched yet, and whether each can resume
```

A resume by id of a stamped session passes the target's `--model` again, so the session is back on its target even when its model was changed inside Kiro since. The rules of [Sessions and resuming](#sessions-and-resuming) apply, in Kiro's words: `-r`/`--resume` and the resume picker (`--resume-picker`, or `--list`) are refused with `--llm`, because Kiro picks the session; without `--llm` they run, with a note where stamps exist. Kiro has no fork, so a session stays on the target it was started with; for another target, start a new session with `--llm`. Switching the model inside Kiro, with `/model`, can't be checked: the launcher runs only at launch.

## In Studio

Studio's **LLMs** tab shows the catalog's targets, each one's launch state and reason, the launch `cct harness explain` describes, and the command that starts it (`cct harness start <harness> --llm <target>`) to copy into a terminal. It edits the fields `cct llm edit` changes, through `cct llm edit`. Studio never starts a harness: the commands it runs ask each harness only for its version. The states are those Studio's server sees: a credential counts as set when its variable is set in Studio's environment, and a launch checks again in its own shell.

## In routing

A routing profile can name a target instead of its own provider, model, endpoint and credential: `llm = "<id>"` and `binding = "<id>"`, the rest taken from the catalog, a provider's `data_policy` included. Such a profile is selected only when its target has passed its test and the worktree's allow-list, where it has one, names it, and launches with `--llm`: see [LLM Routing](llm-routing.md#profiles-that-name-an-llm-catalog-target-400).
